"""Serialisers for the messaging API.

The write serialisers validate input; the read serialisers document (and, for
schema generation, declare) the response shapes. The actual response bodies are
built by ``views`` through ``serialize_message``/``serialize_conversation`` so
that authorisation - the cover URL, the other participant's identity - is
decided at the point of the request, exactly like the listings serialisers do
for ``rejection_reason``.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

from django.conf import settings
from django.urls import reverse
from rest_framework import serializers

if TYPE_CHECKING:
    from campus_market_api.messaging.models import Message


def serialize_message(message: Message) -> dict:
    attachment = None
    if message.attachment_id is not None:
        attachment = {
            "id": str(message.attachment_id),
            "url": reverse(
                "api_v1:uploads:upload-content",
                kwargs={"pk": message.attachment_id},
            ),
        }
    return {
        "id": str(message.pk),
        "seq": message.seq,
        "client_id": str(message.client_id),
        "sender_id": message.sender_id,
        "text": message.body,
        "attachment": attachment,
        "created_at": message.created_at,
    }


# --------------------------------------------------------------------------- #
# response documentation shapes
# --------------------------------------------------------------------------- #


class AttachmentSerializer(serializers.Serializer):
    id = serializers.UUIDField()
    url = serializers.CharField()


class MessageSerializer(serializers.Serializer):
    id = serializers.UUIDField()
    seq = serializers.IntegerField()
    client_id = serializers.UUIDField()
    sender_id = serializers.IntegerField()
    text = serializers.CharField(allow_blank=True)
    attachment = AttachmentSerializer(allow_null=True, required=False)
    created_at = serializers.DateTimeField()


class MessagePageSerializer(serializers.Serializer):
    items = MessageSerializer(many=True)
    has_more = serializers.BooleanField()
    first_seq = serializers.IntegerField(allow_null=True)
    last_seq = serializers.IntegerField(allow_null=True)


class ConversationListingSerializer(serializers.Serializer):
    id = serializers.UUIDField()
    title = serializers.CharField()
    cover = serializers.CharField(allow_null=True)


class OtherUserSerializer(serializers.Serializer):
    id = serializers.IntegerField()
    nickname = serializers.CharField()


class LastMessageSerializer(serializers.Serializer):
    seq = serializers.IntegerField()
    sender_id = serializers.IntegerField()
    text = serializers.CharField(allow_blank=True)
    created_at = serializers.DateTimeField()


class ConversationSerializer(serializers.Serializer):
    id = serializers.UUIDField()
    listing = ConversationListingSerializer()
    other_user = OtherUserSerializer()
    unread_count = serializers.IntegerField()
    last_message = LastMessageSerializer(allow_null=True)
    last_seq = serializers.IntegerField()


class ReadResultSerializer(serializers.Serializer):
    last_read_seq = serializers.IntegerField()


# --------------------------------------------------------------------------- #
# input shapes
# --------------------------------------------------------------------------- #


class ConversationCreateSerializer(serializers.Serializer):
    listing = serializers.UUIDField()


class MessageCreateSerializer(serializers.Serializer):
    client_id = serializers.UUIDField()
    text = serializers.CharField(
        required=False,
        allow_blank=True,
        max_length=settings.MESSAGE_MAX_LENGTH,
    )
    attachment = serializers.UUIDField(required=False, allow_null=True)


class ReadSerializer(serializers.Serializer):
    message_id = serializers.UUIDField()
