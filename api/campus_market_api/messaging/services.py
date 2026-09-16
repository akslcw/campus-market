"""Conversation and message domain services.

Every write goes through here. The rules this module exists to enforce (from
DOMAIN_DESIGN §4.4/§13 and the S3-01 decisions) are not expressible in a
serializer and not guessable at a view's level:

* a conversation exists at most once per (buyer, listing) and carries a listing
  snapshot (title + cover), so its header survives the listing going private;
* sending requires **both** members to be ACTIVE and **not blocked**; the block
  fact is never exposed (裁决 3);
* ``client_id`` is idempotent per (conversation, sender): same content replays,
  different content is a 409, and permission is checked *before* the replay
  (裁决 5);
* ``seq`` is allocated under the conversation row lock and is gap-free on
  rollback; the message row and its outbox event commit together (INV-7).

Lock order follows INV-6: participant user rows (id ASC, FOR SHARE) -> listing
-> conversation -> upload.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

from django.conf import settings
from django.db import transaction
from django.db.models import F
from django.db.models.functions import Greatest

from campus_market_api.core import outbox
from campus_market_api.core.clock import db_now
from campus_market_api.core.locking import lock_user_rows_for_share
from campus_market_api.listings.models import Listing
from campus_market_api.listings.models import ModerationStatus
from campus_market_api.listings.models import SaleStatus
from campus_market_api.uploads.models import Upload
from campus_market_api.uploads.models import UploadKind
from campus_market_api.uploads.models import UploadStatus
from campus_market_api.users.models import User
from campus_market_api.users.models import UserState
from campus_market_api.users.services import blocks_between

from .models import Conversation
from .models import ConversationMember
from .models import Message

if TYPE_CHECKING:
    import uuid


class MessagingDenied(Exception):  # noqa: N818 - the domain's word, not an error
    """A domain rule refused a messaging action.

    ``code`` is the stable machine-readable reason; ``status_code`` is the
    single HTTP status that code always carries; ``detail`` is user-facing copy.
    """

    code = "invalid_message"
    status_code = 400
    detail_default = "That action is not allowed."

    def __init__(self, detail: str | None = None) -> None:
        self.detail = detail or self.detail_default
        super().__init__(self.detail)


class ConversationNotContactable(MessagingDenied):
    code = "listing_not_contactable"
    detail_default = "This listing is not open to new contact."


class InteractionUnavailable(MessagingDenied):
    """A block or a deactivated counterpart; the *reason* is never exposed."""

    code = "interaction_unavailable"
    status_code = 403
    detail_default = "This conversation is not available right now."


class MessageClientIdReused(MessagingDenied):
    code = "message_client_id_reused"
    status_code = 409
    detail_default = (
        "A message with this client id already exists with different content."
    )


class InvalidMessage(MessagingDenied):
    code = "invalid_message"
    detail_default = "A message needs text or an attachment."


class InvalidAttachment(MessagingDenied):
    code = "invalid_attachment"
    detail_default = "The attachment cannot be used for this message."


class MessageNotFound(MessagingDenied):
    code = "not_found"
    status_code = 404
    detail_default = "No such message in this conversation."


def _contactable(listing: Listing) -> bool:
    """S3-01 ``可公开联系``: publicly reachable and open to new contact.

    SOLD and OFF_SHELF are readable-but-not-contactable; ``ops_hidden`` and a
    non-ACTIVE seller already mean the listing is not in the caller's visible
    queryset, but both are re-checked here because they can change between the
    view's read and this transaction.
    """
    return (
        listing.moderation_status == ModerationStatus.APPROVED
        and not listing.ops_hidden
        and listing.sale_status in (SaleStatus.ON_SALE, SaleStatus.RESERVED)
        and listing.seller.state == UserState.ACTIVE
    )


def _cover_upload_id(listing: Listing) -> uuid.UUID | None:
    """The listing's first image upload id, for the conversation snapshot."""
    return (
        listing.images.order_by("position").values_list("upload_id", flat=True).first()
    )


@transaction.atomic
def open_conversation(*, buyer: User, listing_id) -> tuple[Conversation, bool]:
    """Create (or return) the buyer's conversation for a listing.

    Raises ``MessagingDenied`` for the four refused cases. The snapshot columns
    are written once at creation; a later edit of the listing does not update
    an existing conversation's header (the header is history).
    """
    lock_user_rows_for_share([buyer.pk, _listing_seller_hint(listing_id)])
    buyer = User.objects.get(pk=buyer.pk)
    listing = Listing.objects.select_for_update().get(pk=listing_id)
    seller = User.objects.get(pk=listing.seller_id)

    if listing.seller_id == buyer.pk:
        raise ConversationNotContactable("You cannot contact your own listing.")
    if not _contactable(listing):
        raise ConversationNotContactable
    if blocks_between(buyer, seller):
        raise InteractionUnavailable

    conversation, created = Conversation.objects.get_or_create(
        buyer=buyer,
        listing=listing,
        defaults={
            "seller": seller,
            "listing_title": listing.title,
            "cover_id": _cover_upload_id(listing),
        },
    )
    if created:
        ConversationMember.objects.bulk_create(
            [
                ConversationMember(conversation=conversation, user=buyer),
                ConversationMember(conversation=conversation, user=seller),
            ],
        )
        # Tell both already-online members to refresh their conversation list and
        # start listening: the hint is authorised per user by the consumer, so
        # this is safe even if one of them disconnects in the meantime.
        outbox.enqueue(
            event_type="conversation.created",
            aggregate_type="conversation",
            aggregate_id=conversation.pk,
            payload={"buyer_id": buyer.pk, "seller_id": seller.pk},
            dedup_key=f"conversation:{conversation.pk}",
        )
        transaction.on_commit(outbox.wake)
    return conversation, created


@transaction.atomic
def send_message(
    *,
    conversation: Conversation,
    sender: User,
    client_id: uuid.UUID,
    text: str,
    attachment_id: uuid.UUID | None,
) -> Message:
    """Append one message, idempotently.

    The view has already established that ``sender`` is a member; this reads
    the locked rows again so the block/active checks see committed state.
    """
    member_ids = sorted(
        ConversationMember.objects.filter(conversation=conversation).values_list(
            "user_id", flat=True
        ),
    )
    lock_user_rows_for_share(member_ids)

    conversation = Conversation.objects.select_for_update().get(pk=conversation.pk)
    sender = User.objects.get(pk=sender.pk)
    other_ids = [uid for uid in member_ids if uid != sender.pk]
    if not other_ids:
        raise InteractionUnavailable
    other = User.objects.get(pk=other_ids[0])

    text = text.strip() if text else ""
    attachment = _resolve_attachment(attachment_id, sender) if attachment_id else None

    if not text and attachment is None:
        raise InvalidMessage
    if sender.state != UserState.ACTIVE:
        raise InteractionUnavailable
    if other.state != UserState.ACTIVE:
        raise InteractionUnavailable
    if blocks_between(sender, other):
        raise InteractionUnavailable

    # Idempotency before seq allocation (裁决 5).
    existing = Message.objects.filter(
        conversation=conversation,
        sender=sender,
        client_id=client_id,
    ).first()
    if existing is not None:
        if existing.body == text and existing.attachment_id == (
            attachment.pk if attachment else None
        ):
            return existing
        raise MessageClientIdReused

    if attachment is not None:
        _bind_attachment(attachment)

    seq = conversation.next_seq
    message = Message.objects.create(
        conversation=conversation,
        seq=seq,
        client_id=client_id,
        sender=sender,
        body=text,
        attachment=attachment,
    )
    Conversation.objects.filter(pk=conversation.pk).update(next_seq=seq + 1)

    # The sender has read what they just wrote.
    ConversationMember.objects.filter(conversation=conversation, user=sender).update(
        last_read_seq=Greatest(F("last_read_seq"), seq),
    )

    outbox.enqueue(
        event_type="message.created",
        aggregate_type="conversation",
        aggregate_id=conversation.pk,
        payload={
            "seq": seq,
            "sender_id": sender.pk,
            "recipient_ids": [other.pk],
        },
        dedup_key=f"message:{conversation.pk}:{seq}",
    )
    transaction.on_commit(outbox.wake)
    return message


@transaction.atomic
def mark_read(*, conversation: Conversation, user: User, message_id: uuid.UUID) -> int:
    """Advance the caller's read cursor. Never regresses it (Greatest)."""
    try:
        message = Message.objects.get(conversation=conversation, pk=message_id)
    except Message.DoesNotExist as exc:
        raise MessageNotFound from exc

    ConversationMember.objects.filter(conversation=conversation, user=user).update(
        last_read_seq=Greatest(F("last_read_seq"), message.seq),
    )
    return ConversationMember.objects.get(
        conversation=conversation, user=user
    ).last_read_seq


def list_messages(
    *,
    conversation: Conversation,
    after: int | None = None,
    before: int | None = None,
    limit: int = settings.MESSAGE_PAGE_LIMIT,
) -> tuple[list[Message], bool, int | None, int | None]:
    """Keyset page. Items are always ascending; cursors are null when empty."""

    def _take_ascending(qs):
        return list(qs.order_by("seq")[:limit])

    def _take_descending(qs):
        return list(reversed(qs.order_by("-seq")[:limit]))

    if after is not None:
        items = _take_ascending(
            Message.objects.filter(conversation=conversation, seq__gt=after),
        )
        has_more = (
            Message.objects.filter(
                conversation=conversation, seq__gt=items[-1].seq
            ).exists()
            if items
            else False
        )
    elif before is not None:
        items = _take_descending(
            Message.objects.filter(conversation=conversation, seq__lt=before),
        )
        has_more = (
            Message.objects.filter(
                conversation=conversation, seq__lt=items[0].seq
            ).exists()
            if items
            else False
        )
    else:
        items = _take_descending(
            Message.objects.filter(conversation=conversation),
        )
        has_more = (
            Message.objects.filter(
                conversation=conversation, seq__lt=items[0].seq
            ).exists()
            if items
            else False
        )

    first_seq = items[0].seq if items else None
    last_seq = items[-1].seq if items else None
    return items, has_more, first_seq, last_seq


def _listing_seller_hint(listing_id) -> int | None:
    return (
        Listing.objects.filter(pk=listing_id)
        .values_list("seller_id", flat=True)
        .first()
    )


def _resolve_attachment(attachment_id, sender) -> Upload:
    try:
        upload = Upload.objects.select_for_update().get(
            pk=attachment_id,
            owner=sender,
            kind=UploadKind.CHAT,
        )
    except Upload.DoesNotExist as exc:
        raise InvalidAttachment(
            "The attachment does not belong to you or is not a chat image."
        ) from exc
    if upload.status != UploadStatus.UNBOUND:
        raise InvalidAttachment("The attachment is already used elsewhere.")
    return upload


def _bind_attachment(upload: Upload) -> None:
    Upload.objects.filter(pk=upload.pk).update(
        status=UploadStatus.BOUND,
        bound_at=db_now(),
    )
