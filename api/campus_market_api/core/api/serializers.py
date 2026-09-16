"""Serialisers for the endpoints in ``core``.

``SiteConfigSerializer`` documents the payload for the OpenAPI schema; the
values themselves come from ``site_config.site_config`` so that the allowlist
lives in one place.
"""

from __future__ import annotations

from rest_framework import serializers


class SiteConfigSerializer(serializers.Serializer):
    """``GET /api/v1/config/``.

    Every text field is ``allow_blank`` on purpose: blank is the documented
    answer for "this deployment has not configured it", not a validation
    failure and not an empty string the client should treat as content.

    Read-only throughout - this endpoint has no write side. The values are
    deployment configuration, set through the environment, and a writable API
    for them would be a way to change the terms every user sees without any of
    the review the rest of the system applies to user-visible content.
    """

    site_name = serializers.CharField(
        allow_blank=True,
        help_text=(
            "Name of this marketplace deployment. Empty when unconfigured; "
            "the client shows its own fallback."
        ),
    )
    campus_name = serializers.CharField(
        allow_blank=True,
        help_text=(
            "The campus this deployment serves. Empty when unconfigured - the "
            "institution's name is deliberately not in the source tree."
        ),
    )
    contact = serializers.CharField(
        allow_blank=True,
        help_text=(
            "How to reach the operators. Empty when unconfigured; never "
            "invented, because a wrong contact address is worse than none."
        ),
    )
    terms = serializers.CharField(
        allow_blank=True,
        help_text="Operator-written terms / trade description. Plain text.",
    )
    privacy = serializers.CharField(
        allow_blank=True,
        help_text="Operator-written privacy notice. Plain text.",
    )
    trade_rules = serializers.CharField(
        allow_blank=True,
        help_text="Operator-written trade rules. Plain text.",
    )
    max_images_per_listing = serializers.IntegerField(
        help_text=(
            "How many images one listing may carry. Published here so the "
            "listing form can enforce it before uploading anything."
        ),
    )
