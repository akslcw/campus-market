"""Messaging: conversations, membership, messages.

DOMAIN_DESIGN.md sections 4.4 and 13, plus the S3-01 decisions in
docs/PHASE3_DECISIONS.md. The shapes that matter:

* one conversation per (buyer, listing), idempotent by construction;
* a **listing snapshot** (title + cover upload) recorded at creation time, so a
  conversation keeps its history and header even after the listing is edited,
  taken off the shelf or hidden by an operator - and the cover is authorised
  through the conversation membership, never through the listing's current
  visibility (裁决 3/4);
* a per-conversation monotonic ``seq``, and the sender-inclusive ``client_id``
  idempotency key (裁决 5);
* the composite foreign key ``fk_messages_sender_is_member``, enforcing at the
  database that a message's sender is a member of its conversation.
"""

from __future__ import annotations

import uuid

from django.conf import settings
from django.db import models
from django.db.models import F
from django.db.models import Q

MAX_MESSAGE_BODY_LENGTH_HINT = 4000


class Conversation(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    listing = models.ForeignKey(
        "listings.Listing",
        verbose_name="listing",
        related_name="conversations",
        on_delete=models.PROTECT,
    )
    buyer = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        verbose_name="buyer",
        related_name="conversations_as_buyer",
        on_delete=models.PROTECT,
    )
    seller = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        verbose_name="seller",
        related_name="conversations_as_seller",
        on_delete=models.PROTECT,
    )
    # Snapshot, independent of the listing's current state (裁决 4):
    # ``listing_title`` and ``cover`` keep the header usable when the listing
    # has since been edited, hidden by an operator, or its seller banned.
    listing_title = models.CharField(max_length=120)
    cover = models.ForeignKey(
        "uploads.Upload",
        verbose_name="cover",
        related_name="conversation_covers",
        null=True,
        blank=True,
        # RESTRICT: the cover file must outlive the conversation, and the
        # orphan-upload sweep must never take it out from under a header.
        on_delete=models.RESTRICT,
    )

    next_seq = models.PositiveBigIntegerField(default=1)

    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["-updated_at"]
        constraints = [
            models.UniqueConstraint(
                fields=["buyer", "listing"],
                name="uq_conversations_buyer_listing",
            ),
            models.CheckConstraint(
                condition=~Q(buyer=F("seller")),
                name="ck_conversations_not_self",
            ),
            models.CheckConstraint(
                condition=Q(next_seq__gte=1),
                name="ck_conversations_next_seq_positive",
            ),
        ]

    def __str__(self) -> str:
        return f"conversation {self.pk}"


class ConversationMember(models.Model):
    """Who participates. ``last_read_seq`` is the read cursor (裁决 5)."""

    conversation = models.ForeignKey(
        Conversation,
        verbose_name="conversation",
        related_name="members",
        on_delete=models.CASCADE,
    )
    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        verbose_name="user",
        related_name="conversation_memberships",
        on_delete=models.CASCADE,
    )
    last_read_seq = models.PositiveBigIntegerField(default=0)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        # This unique pair is also the target of the composite FK that stops a
        # non-member sender from writing into a conversation.
        constraints = [
            models.UniqueConstraint(
                fields=["conversation", "user"],
                name="uq_conversation_members",
            ),
        ]

    def __str__(self) -> str:
        return f"{self.conversation_id} <- {self.user_id}"


class Message(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    conversation = models.ForeignKey(
        Conversation,
        verbose_name="conversation",
        related_name="messages",
        on_delete=models.CASCADE,
    )
    seq = models.PositiveBigIntegerField()
    client_id = models.UUIDField()
    sender = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        verbose_name="sender",
        related_name="messages",
        on_delete=models.CASCADE,
    )
    body = models.TextField(blank=True, default="")
    attachment = models.ForeignKey(
        "uploads.Upload",
        verbose_name="attachment",
        related_name="chat_messages",
        null=True,
        blank=True,
        # RESTRICT: an attachment that belongs to a sent message must not be
        # reclaimed by the orphan-upload sweep.
        on_delete=models.RESTRICT,
    )
    created_at = models.DateTimeField(auto_now_add=True, db_index=True)

    class Meta:
        ordering = ["seq"]
        constraints = [
            models.UniqueConstraint(
                fields=["conversation", "seq"],
                name="uq_messages_conversation_seq",
            ),
            models.UniqueConstraint(
                fields=["conversation", "sender", "client_id"],
                name="uq_messages_sender_client_id",
            ),
            # At least one of text / attachment (裁决 5, of DOMAIN_DESIGN 4.4).
            models.CheckConstraint(
                condition=~Q(body="") | Q(attachment__isnull=False),
                name="ck_messages_not_empty",
            ),
            models.CheckConstraint(
                condition=Q(seq__gte=1),
                name="ck_messages_seq_positive",
            ),
        ]

    def __str__(self) -> str:
        return f"{self.conversation_id}#{self.seq} {self.sender_id}"
