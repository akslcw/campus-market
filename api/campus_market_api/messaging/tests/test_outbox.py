"""Outbox durability: message events are written with the message and delivered
by the sweep, so a lost post-commit wake cannot strand a delivery."""

from __future__ import annotations

import uuid
from datetime import timedelta

import pytest
from django.utils import timezone

from campus_market_api.core import outbox
from campus_market_api.core.models import OutboxEvent
from campus_market_api.listings.tests.factories import make_on_sale_listing
from campus_market_api.messaging import services
from campus_market_api.messaging.tests.factories import make_conversation
from campus_market_api.users.tests.factories import UserFactory

pytestmark = pytest.mark.django_db


def _conversation_and_message():
    seller = UserFactory(verified=True)
    buyer = UserFactory(verified=True)
    listing = make_on_sale_listing(seller)
    conversation = make_conversation(buyer, listing)
    message = services.send_message(
        conversation=conversation,
        sender=buyer,
        client_id=uuid.uuid4(),
        text="hello outbox",
        attachment_id=None,
    )
    # These tests reason about the message event alone; publish the conversation
    # event so it is not the "due" row ``dispatch_due`` picks up first.
    OutboxEvent.objects.filter(event_type="conversation.created").update(
        published_at=timezone.now(),
        attempts=1,
    )
    return conversation, message


def test_sending_writes_an_unpublished_outbox_event():
    conversation, message = _conversation_and_message()

    event = OutboxEvent.objects.get(
        dedup_key=f"message:{conversation.pk}:{message.seq}"
    )

    assert event.event_type == "message.created"
    assert event.aggregate_type == "conversation"
    assert event.published_at is None
    assert set(event.payload) == {"seq", "sender_id", "recipient_ids"}
    assert event.payload["seq"] == message.seq
    assert event.payload["sender_id"] == message.sender_id


def test_creating_a_conversation_writes_a_conversation_event():
    seller = UserFactory(verified=True)
    buyer = UserFactory(verified=True)
    listing = make_on_sale_listing(seller)

    conversation = make_conversation(buyer, listing)

    event = OutboxEvent.objects.get(dedup_key=f"conversation:{conversation.pk}")
    assert event.event_type == "conversation.created"
    assert event.payload == {"buyer_id": buyer.pk, "seller_id": seller.pk}


def test_dispatch_due_publishes_and_marks_the_event():
    conversation, _ = _conversation_and_message()

    dispatched = outbox.dispatch_due()

    event = OutboxEvent.objects.get(dedup_key=f"message:{conversation.pk}:1")
    assert dispatched == 1
    assert event.published_at is not None
    assert event.attempts >= 1


def test_a_failed_dispatch_waits_the_backoff_then_is_retried():
    """A failed dispatch backs off via ``next_attempt_at``, then is retried."""
    conversation, _ = _conversation_and_message()
    event = OutboxEvent.objects.get(dedup_key=f"message:{conversation.pk}:1")

    # A prior failure recorded ``next_attempt_at`` in the future: the sweep backs off.
    OutboxEvent.objects.filter(pk=event.pk).update(
        attempts=1,
        last_error="x",
        next_attempt_at=timezone.now() + timedelta(seconds=60),
    )
    event.refresh_from_db()
    assert outbox.dispatch_due() == 0
    assert event.last_error  # still unpublished, still recorded

    # Once the backoff elapses (past ``next_attempt_at``), the sweep retries.
    OutboxEvent.objects.filter(pk=event.pk).update(
        next_attempt_at=timezone.now() - timedelta(seconds=1),
    )
    assert outbox.dispatch_due() == 1
    event.refresh_from_db()
    assert event.published_at is not None
    assert event.next_attempt_at is None
    assert event.last_attempt_at is not None


def test_an_unknown_event_type_is_not_silently_published():
    """A dispatcherless event is a defect: recorded as failed, not marked done."""
    OutboxEvent.objects.create(
        event_type="nonexistent.event",
        aggregate_type="conversation",
        aggregate_id="x",
        payload={},
        dedup_key="unknown",
    )

    assert outbox.dispatch_due() == 1
    event = OutboxEvent.objects.get(dedup_key="unknown")
    assert event.published_at is None
    assert event.last_error
    assert event.next_attempt_at is not None


def test_backed_off_events_do_not_starve_due_events_behind_them():
    """The deadline filter must run before the limit, not after it.

    If the sweep first took ``batch_size`` oldest rows and only then skipped the
    backed-off ones, a wall of ``next_attempt_at``-in-the-future events would
    consume the whole batch and the due event behind them would never dispatch.
    """
    future = timezone.now() + timedelta(seconds=60)
    for i in range(5):
        OutboxEvent.objects.create(
            event_type="message.created",
            aggregate_type="conversation",
            aggregate_id=f"conv-{i}",
            payload={"seq": 1, "sender_id": 1, "recipient_ids": [2]},
            dedup_key=f"backed-{i}",
            attempts=3,
            last_error="x",
            next_attempt_at=future,
        )
    due = OutboxEvent.objects.create(
        event_type="message.created",
        aggregate_type="conversation",
        aggregate_id="conv-due",
        payload={"seq": 1, "sender_id": 1, "recipient_ids": [2]},
        dedup_key="due",
    )

    dispatched = outbox.dispatch_due(batch_size=5)

    due.refresh_from_db()
    assert dispatched == 1
    assert due.published_at is not None
