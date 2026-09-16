"""The realtime consumer: auth, strict Origin, group fan-out, revocation.

Run against a real channel layer (Valkey) and a real session, via
``asyncio.run`` inside ``transaction=True`` tests so the consumer's database
thread sees committed rows. Deterministic claims:

* only an authenticated, allowed-origin upgrade is accepted;
* server-scoped groups are derived from membership, not from the client;
* a dispatched ``message.created`` event reaches a member's open connection as
  a hint (id + seq + sender), never a body;
* ``revoke_user_channels`` closes the connection with the application code 4401.
"""

from __future__ import annotations

import asyncio
import uuid

import pytest
from asgiref.sync import async_to_sync
from asgiref.sync import sync_to_async
from channels.layers import get_channel_layer
from channels.testing import WebsocketCommunicator
from django.test import Client

from campus_market_api.core import outbox
from campus_market_api.listings.tests.factories import make_on_sale_listing
from campus_market_api.messaging import services
from campus_market_api.messaging.consumers import revoke_user_channels
from campus_market_api.messaging.tests.factories import make_conversation
from campus_market_api.users.tests.factories import UserFactory
from config.asgi import application

pytestmark = pytest.mark.django_db(transaction=True)

WS_PATH = "/ws/notifications/"


@pytest.fixture(autouse=True)
def _isolated_channels():
    layer = get_channel_layer()
    async_to_sync(layer.flush)()
    yield
    async_to_sync(layer.flush)()


@pytest.fixture(scope="module", autouse=True)
def _reseed_site_after_module(django_db_blocker):
    """TransactionTestCase flushes every table; re-seed the Site for later modules."""
    yield
    from campus_market_api.conftest import seed_site

    with django_db_blocker.unblock():
        seed_site()


def _sessionid(user) -> str:
    client = Client()
    client.force_login(user)
    return client.cookies["sessionid"].value


def _headers(sessionid, origin: bytes = b"http://testserver"):
    return [
        (b"cookie", f"sessionid={sessionid}".encode()),
        (b"origin", origin),
    ]


def test_an_authenticated_user_with_allowed_origin_connects():
    user = UserFactory(verified=True)
    headers = _headers(_sessionid(user))

    async def scenario():
        communicator = WebsocketCommunicator(application, WS_PATH, headers=headers)
        connected, _ = await communicator.connect()
        greeting = await communicator.receive_json_from()
        await communicator.disconnect()
        return connected, greeting

    connected, greeting = asyncio.run(scenario())
    assert connected is True
    assert greeting == {"type": "connected"}


def test_a_disallowed_origin_is_refused():
    user = UserFactory(verified=True)
    headers = _headers(_sessionid(user), origin=b"http://evil.example")

    async def scenario():
        communicator = WebsocketCommunicator(application, WS_PATH, headers=headers)
        connected, _ = await communicator.connect()
        return connected

    assert asyncio.run(scenario()) is False


def test_an_unauthenticated_upgrade_is_refused():
    async def scenario():
        communicator = WebsocketCommunicator(
            application,
            WS_PATH,
            headers=[(b"origin", b"http://testserver")],
        )
        connected, _ = await communicator.connect()
        return connected

    assert asyncio.run(scenario()) is False


async def _receive_until(communicator, kind: str, limit: int = 20):
    for _ in range(limit):
        message = await communicator.receive_json_from(timeout=5)
        if message["type"] == kind:
            return message
    raise AssertionError(f"did not receive a {kind} hint")


def test_a_member_receives_a_message_hint_without_the_body():
    seller = UserFactory(verified=True)
    buyer = UserFactory(verified=True)
    listing = make_on_sale_listing(seller)
    conversation = make_conversation(buyer, listing)
    # Dispatch the conversation.created event so only the message event remains.
    outbox.dispatch_due()

    headers = _headers(_sessionid(buyer))

    async def scenario():
        await sync_to_async(services.send_message)(
            conversation=conversation,
            sender=seller,
            client_id=uuid.uuid4(),
            text="not in the hint",
            attachment_id=None,
        )
        communicator = WebsocketCommunicator(application, WS_PATH, headers=headers)
        connected, _ = await communicator.connect()
        assert connected is True
        assert await communicator.receive_json_from() == {"type": "connected"}

        await sync_to_async(outbox.dispatch_due)()
        hint = await _receive_until(communicator, "message")
        await communicator.disconnect()
        return hint

    hint = asyncio.run(scenario())
    assert hint["conversation_id"] == str(conversation.pk)
    assert hint["seq"] == 1
    assert hint["sender_id"] == seller.pk
    assert "text" not in hint


def test_an_online_member_gets_the_new_conversation_hint_and_first_message():
    """A conversation created *after* the socket opened still reaches the member."""
    seller = UserFactory(verified=True)
    buyer = UserFactory(verified=True)
    listing = make_on_sale_listing(seller)
    headers = _headers(_sessionid(seller))

    async def scenario():
        communicator = WebsocketCommunicator(application, WS_PATH, headers=headers)
        connected, _ = await communicator.connect()
        assert connected is True
        assert await communicator.receive_json_from() == {"type": "connected"}

        # Buyer opens the conversation and sends the first message, all while
        # the seller's socket is already open.
        await sync_to_async(_open_and_send)(buyer, listing)
        await sync_to_async(outbox.dispatch_due)()

        first = await _receive_until(communicator, "conversation")
        second = await _receive_until(communicator, "message")
        await communicator.disconnect()
        return first, second

    conversation_hint, message_hint = asyncio.run(scenario())
    assert conversation_hint["type"] == "conversation"
    assert message_hint["type"] == "message"
    assert message_hint["seq"] == 1
    assert message_hint["sender_id"] == buyer.pk


def _open_and_send(buyer, listing):
    from campus_market_api.messaging import services

    conversation, _ = services.open_conversation(buyer=buyer, listing_id=listing.pk)
    services.send_message(
        conversation=conversation,
        sender=buyer,
        client_id=uuid.uuid4(),
        text="first",
        attachment_id=None,
    )


def test_revocation_closes_the_connection_with_code_4401():
    user = UserFactory(verified=True)
    headers = _headers(_sessionid(user))

    async def scenario():
        communicator = WebsocketCommunicator(application, WS_PATH, headers=headers)
        connected, _ = await communicator.connect()
        assert connected is True
        assert await communicator.receive_json_from() == {"type": "connected"}

        await sync_to_async(revoke_user_channels)(user.pk)

        code = None
        for _ in range(10):
            message = await communicator.receive_output(timeout=5)
            if message["type"] == "websocket.close":
                code = message.get("code")
                break
        await communicator.disconnect()
        return code

    assert asyncio.run(scenario()) == 4401


def test_the_logout_signal_revokes_the_live_connection():
    """Real HTTP logout (allauth's DELETE) fires ``user_logged_out``; that receiver
    must close the authenticated socket, exactly as it does for a ban."""
    user = UserFactory(verified=True)
    headers = _headers(_sessionid(user))

    async def scenario():
        communicator = WebsocketCommunicator(application, WS_PATH, headers=headers)
        connected, _ = await communicator.connect()
        assert connected is True
        assert await communicator.receive_json_from() == {"type": "connected"}

        await sync_to_async(_send_logout_signal)(user)

        code = None
        for _ in range(10):
            message = await communicator.receive_output(timeout=5)
            if message["type"] == "websocket.close":
                code = message.get("code")
                break
        await communicator.disconnect()
        return code

    assert asyncio.run(scenario()) == 4401


def _send_logout_signal(user):
    from django.contrib.auth.signals import user_logged_out

    from campus_market_api.users.models import User

    user_logged_out.send(sender=User, user=user)


def test_a_banned_account_cannot_keep_receiving_hints():
    """Without any revoke signal, the next inbound hint is refused (fail-closed)."""
    seller = UserFactory(verified=True)
    buyer = UserFactory(verified=True)
    listing = make_on_sale_listing(seller)
    conversation = make_conversation(buyer, listing)
    outbox.dispatch_due()  # publish the conversation.created event first

    headers = _headers(_sessionid(seller))

    async def scenario():
        communicator = WebsocketCommunicator(application, WS_PATH, headers=headers)
        connected, _ = await communicator.connect()
        assert connected is True
        assert await communicator.receive_json_from() == {"type": "connected"}

        # A message targets the seller while they are still ACTIVE, THEN the
        # account is banned without any revoke signal, THEN the hint is
        # dispatched. The consumer must refuse it and close.
        await sync_to_async(services.send_message)(
            conversation=conversation,
            sender=buyer,
            client_id=uuid.uuid4(),
            text="should not arrive",
            attachment_id=None,
        )
        await sync_to_async(_ban_direct)(seller.pk)
        await sync_to_async(outbox.dispatch_due)()

        code = None
        received_hint = False
        for _ in range(10):
            message = await communicator.receive_output(timeout=5)
            if message["type"] == "websocket.close":
                code = message.get("code")
                break
            # The consumer must not forward any hint on the way out.
            if message.get("type") in ("message", "conversation"):
                received_hint = True
        await communicator.disconnect()
        return code, received_hint

    code, received_hint = asyncio.run(scenario())
    assert code == 4401
    assert received_hint is False


def _ban_direct(user_id):
    from campus_market_api.users.models import User

    User.objects.filter(pk=user_id).update(state="BANNED")
