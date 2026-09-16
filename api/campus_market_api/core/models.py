"""Cross-cutting models shared by every domain app.

Until S3-01 this package deliberately held no models (see the pre-S3-01
``__init__`` docstring). ``OutboxEvent`` is the first of the four cross-cutting
models DOMAIN_DESIGN.md assigns to ``core`` (the others are ``IdempotencyKey``,
``AuditLog`` and ``SiteConfig``); it lands now because S3-01 commits to
delivering realtime events through an outbox, not because the whole set is
ready.
"""

from __future__ import annotations

import uuid

from django.db import models


class OutboxEvent(models.Model):
    """A domain event, written in the writing transaction and dispatched after.

    The point of the outbox is INV-7: the state change and the event must be
    written in the same transaction, and the event is only *published* after
    the transaction commits. A row with ``published_at IS NULL`` is "written
    but not yet delivered" and is picked up by the beat sweep, which is what
    makes `message.send` crash-proof: even if the post-commit wake task is lost
    (process restart, broker down), the event is still on disk and will be
    delivered on the next sweep.

    Consumers must be idempotent. The realtime consumer only fans out a hint
    (conversation id + seq + sender id), and clients refetch authoritative
    state over REST, so a duplicate delivery is harmless.
    """

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    event_type = models.CharField(max_length=64)
    aggregate_type = models.CharField(max_length=64)
    # Stored as a string (a UUID string or an integer id): the aggregate id of
    # a message is a conversation UUID, of an order would be an order UUID.
    aggregate_id = models.CharField(max_length=64)
    payload = models.JSONField(default=dict)
    # Unique per logical event. A message has one row per (conversation, seq).
    dedup_key = models.CharField(
        max_length=160,
        unique=True,
        null=True,
        blank=True,
    )
    created_at = models.DateTimeField(auto_now_add=True, db_index=True)
    published_at = models.DateTimeField(null=True, blank=True)
    attempts = models.PositiveIntegerField(default=0)
    last_error = models.TextField(blank=True, default="")
    # Retry bookkeeping. ``next_attempt_at`` is when the sweep may try again
    # after a failure; ``last_attempt_at`` stamps the latest attempt. Both are
    # NULL for a row that has never been attempted. The sweep's backoff is
    # computed from these, *not* from ``created_at`` (an old event would
    # otherwise be retried back-to-back until its attempts budget ran out).
    last_attempt_at = models.DateTimeField(null=True, blank=True)
    next_attempt_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["created_at"]
        indexes = [
            # The sweep's query: unpublished events, oldest first.
            models.Index(
                fields=["published_at", "created_at"],
                name="ix_outbox_unpublished",
            ),
        ]

    def __str__(self) -> str:
        return f"{self.event_type} {self.aggregate_type}:{self.aggregate_id}"
