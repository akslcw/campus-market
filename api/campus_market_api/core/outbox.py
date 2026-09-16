"""Outbox write helpers and the dispatch sweep.

Three responsibilities, kept in one place so the two call sites (the domain
service that enqueues, and the Celery task that dispatches) cannot drift apart:

* ``enqueue`` - write an event *inside* the writing transaction. The caller is
  responsible for already being inside ``transaction.atomic``; the event and
  the state change commit together or not at all.
* ``wake`` - the post-commit nudge. ``transaction.on_commit`` only *schedules*
  this; it is deliberately best-effort and never raises, because the real
  guarantee is the sweep below, not this wake.
* ``dispatch_due`` - deliver everything that is due, mark success/failure, and
  never raise out of the loop: one bad event must not stop the rest of the
  batch.

Retry timing uses ``next_attempt_at`` (written on failure) rather than
``created_at``: an old event that failed once must wait the backoff again, not
be retried back-to-back until its attempts budget is exhausted. An event whose
``event_type`` has no dispatcher is a defect and is recorded as a failure, never
silently marked published.
"""

from __future__ import annotations

import asyncio
import logging

from asgiref.sync import async_to_sync
from channels.layers import get_channel_layer
from django.db.models import Q
from django.utils import timezone

from .models import OutboxEvent

logger = logging.getLogger(__name__)

DEFAULT_MAX_ATTEMPTS = 10
# Base backoff between a failure and the next attempt. Doubles each attempt.
BASE_RETRY_SECONDS = 5
MAX_RETRY_SECONDS = 300


def _backoff_after(attempts: int):
    seconds = min(BASE_RETRY_SECONDS * (2 ** max(0, attempts)), MAX_RETRY_SECONDS)
    return timezone.now() + timezone.timedelta(seconds=seconds)


def enqueue(
    *, event_type, aggregate_type, aggregate_id, payload, dedup_key=None
) -> OutboxEvent:
    """Write one event. Caller must be inside the writing transaction."""
    return OutboxEvent.objects.create(
        event_type=event_type,
        aggregate_type=aggregate_type,
        aggregate_id=str(aggregate_id),
        payload=payload,
        dedup_key=dedup_key,
    )


def wake() -> None:
    """Best-effort post-commit wake. The sweep is the real recovery path."""
    # Lazy import: this module is imported by messaging services, and importing
    # the task module at module scope would drag celery into every unit test's
    # import graph for no reason.
    from campus_market_api.core import tasks  # noqa: PLC0415

    try:
        tasks.publish_outbox.apply_async()
    except Exception:  # noqa: BLE001 - a lost wake must never surface to the writer
        logger.debug(
            "outbox wake could not be scheduled; the sweep will recover", exc_info=True
        )


async def _dispatch_async(event: OutboxEvent, layer) -> None:
    """Fan out one event to the right group(s). Hints only, never bodies."""
    if event.event_type == "message.created":
        payload = event.payload
        recipients = payload["recipient_ids"]
        await asyncio.gather(
            *[
                layer.group_send(
                    f"user-{recipient_id}",
                    {
                        "type": "message.new",
                        "conversation_id": event.aggregate_id,
                        "seq": payload["seq"],
                        "sender_id": payload["sender_id"],
                    },
                )
                for recipient_id in recipients
            ],
        )
        return

    if event.event_type == "conversation.created":
        payload = event.payload
        hint = {
            "type": "conversation.new",
            "conversation_id": event.aggregate_id,
        }
        await asyncio.gather(
            layer.group_send(f"user-{payload['buyer_id']}", hint),
            layer.group_send(f"user-{payload['seller_id']}", hint),
        )
        return

    raise ValueError(f"unknown outbox event type {event.event_type!r}")


def dispatch_due(
    *, batch_size: int = 100, max_attempts: int = DEFAULT_MAX_ATTEMPTS
) -> int:
    """Deliver every due unpublished event. Returns how many were attempted."""
    layer = get_channel_layer()
    if layer is None:
        logger.warning("no channel layer configured; outbox events stay unpublished")
        return 0

    now = timezone.now()
    # The due-ness filter is applied *before* the limit: taking the batch first
    # (then skipping backed-off rows in Python) would let a wall of
    # ``next_attempt_at``-in-the-future events starve the due events behind them.
    events = list(
        OutboxEvent.objects.filter(
            published_at__isnull=True,
            attempts__lt=max_attempts,
        )
        .filter(Q(next_attempt_at__isnull=True) | Q(next_attempt_at__lte=now))
        .order_by("created_at")[:batch_size],
    )
    dispatched = 0
    for event in events:
        dispatched += 1
        try:
            async_to_sync(_dispatch_async)(event, layer)
        except Exception as exc:  # noqa: BLE001 - record and move on
            OutboxEvent.objects.filter(pk=event.pk).update(
                attempts=event.attempts + 1,
                last_error=str(exc)[:500],
                last_attempt_at=now,
                next_attempt_at=_backoff_after(event.attempts + 1),
            )
            logger.debug("outbox dispatch failed for %s: %s", event.pk, exc)
        else:
            OutboxEvent.objects.filter(pk=event.pk).update(
                published_at=now,
                attempts=event.attempts + 1,
                last_attempt_at=now,
                next_attempt_at=None,
            )
    return dispatched
