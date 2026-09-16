from __future__ import annotations

from rest_framework import serializers

from campus_market_api.uploads.models import Upload
from campus_market_api.uploads.models import UploadKind


class UploadSerializer(serializers.ModelSerializer):
    """Metadata for one stored upload.

    ``storage_key``, ``sha256`` and the owner are deliberately absent: the
    client addresses an upload by id and reads it through the authenticated
    content endpoint, and nothing about the on-disk layout needs to leave the
    server.
    """

    class Meta:
        model = Upload
        fields = ["id", "kind", "mime", "bytes", "width", "height", "created_at"]
        read_only_fields = fields


class UploadCreateSerializer(serializers.Serializer):
    """Input for ``POST /api/v1/uploads/``."""

    file = serializers.FileField()
    kind = serializers.ChoiceField(
        choices=[UploadKind.LISTING, UploadKind.CHAT, UploadKind.EVIDENCE],
    )
