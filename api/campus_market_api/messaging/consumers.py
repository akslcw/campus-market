"""The notification/chat realtime consumer.

S3-01 scope (裁决 4/5/6): the websocket is a hint channel, not the source of
truth. The server pushes resource ids and sequence numbers - never a message
body - and the client refetches authoritative state over REST.

Authorization is continuous, not just at the handshake. Every inbound hint is
re-authorised server side before it is forwarded: the session must still be
valid, the account still ``ACTIVE``, and the user still a member of the target
conversation - otherwise the connection is closed. A best-effort
``session.revoked`` group message still closes a connection promptly on
logout/ban, but it is *not* the security boundary; the per-event re-check is,
so a lost revoke message cannot let a dead connection keep receiving hints.

Group membership is deliberately only the account's own ``user-<id>`` group:
hints for conversations are dispatched to the participants' user groups (see
``core.outbox``), so a conversation created *after* this connection opened still
reaches it - the client cannot subscribe to arbitrary groups, and it does not
need to.
"""

from __future__ import annotations

import logging

from asgiref.sync import async_to_sync
from channels.db import database_sync_to_async
from channels.generic.websocket import AsyncJsonWebsocketConsumer
from channels.layers import get_channel_layer
from django.conf import settings
from django.utils import timezone

from campus_market_api.messaging.models import ConversationMember
from campus_market_api.users.models import UserState

logger = logging.getLogger(__name__)


def revoke_user_channels(user_id) -> None:
    """Tell every live connection owned by ``user_id`` to close.

    Best-effort: if the channel layer is absent or the send fails, the account
    is still refused on its next handshake and on its next inbound hint - the
    close here is about *promptness*, not the security boundary itself.
    """
    layer = get_channel_layer()
    if layer is None:
        return
    try:
        async_to_sync(layer.group_send)(
            f"user-{user_id}",
            {"type": "session.revoked"},
        )
    except Exception:  # noqa: BLE001 - revoke is best-effort by design
        logger.debug("could not revoke channels for user %s", user_id, exc_info=True)


class NotificationConsumer(AsyncJsonWebsocketConsumer):
    """Session-authenticated, strictly origin-checked, continuously authorised."""

    def _origin(self) -> str | None:
        for key, value in self.scope.get("headers") or []:
            if key == b"origin":
                return value.decode()
        return None

    def _origin_allowed(self) -> bool:
        # Strict: a browser always sends Origin; anything absent or not on the
        # allowlist is refused. Fail closed (empty allowlist rejects all).
        origin = self._origin()
        return origin is not None and origin in set(settings.WS_ALLOWED_ORIGINS)

    @database_sync_to_async
    def _user_context(self):
        user = self.scope["user"]
        if user is None or not user.is_authenticated:
            return None
        session = self.scope.get("session")
        session_key = session.session_key if session is not None else None
        return {
            "pk": user.pk,
            "active": user.state == UserState.ACTIVE,
            "session_key": session_key,
        }

    @database_sync_to_async
    def _authorized_for(self, conversation_id) -> bool:
        """Continuous re-authorisation: session, account state, membership."""
        if not getattr(self, "user_id", None) or not getattr(
            self, "_session_key", None
        ):
            return False

        # The session must still exist and still authenticate the same user.
        from django.contrib.sessions.models import Session  # noqa: PLC0415

        try:
            stored = Session.objects.get(session_key=self._session_key)
        except Session.DoesNotExist:
            return False
        if stored.expire_date is not None and stored.expire_date <= timezone.now():
            return False
        if str(stored.get_decoded().get("_auth_user_id")) != str(self.user_id):
            return False

        # The account must still be ACTIVE (catches ban/deactivation even when
        # the revoke group_send was lost).
        from campus_market_api.users.models import User  # noqa: PLC0415

        user = User.objects.get(pk=self.user_id)
        if user.state != UserState.ACTIVE:
            return False

        # And still a member of the conversation being hinted about.
        return ConversationMember.objects.filter(
            conversation_id=conversation_id,
            user_id=self.user_id,
        ).exists()

    async def connect(self):
        context = await self._user_context()
        if context is None or not context["active"]:
            await self.close()
            return
        if not self._origin_allowed():
            await self.close()
            return

        self.user_id = context["pk"]
        self._session_key = context["session_key"]

        await self.accept()
        await self.channel_layer.group_add(f"user-{self.user_id}", self.channel_name)
        await self.send_json({"type": "connected"})

    async def disconnect(self, code):
        if hasattr(self, "user_id"):
            await self.channel_layer.group_discard(
                f"user-{self.user_id}",
                self.channel_name,
            )

    async def receive_json(self, content, **kwargs):
        # The client has nothing to say in S3-01; sending goes over REST, which
        # re-runs the block/active/idempotency rules a hint channel cannot.
        return

    # -- inbound from the channel layer ------------------------------------- #

    async def message_new(self, event):
        if not await self._authorized_for(event["conversation_id"]):
            await self.close(code=4401)
            return
        await self.send_json(
            {
                "type": "message",
                "conversation_id": event["conversation_id"],
                "seq": event["seq"],
                "sender_id": event["sender_id"],
            },
        )

    async def conversation_new(self, event):
        if not await self._authorized_for(event["conversation_id"]):
            await self.close(code=4401)
            return
        await self.send_json(
            {
                "type": "conversation",
                "conversation_id": event["conversation_id"],
            },
        )

    async def session_revoked(self, event):
        # 4401: application-defined "re-authentication required".
        await self.close(code=4401)
