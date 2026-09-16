"""Public configuration endpoint."""

from __future__ import annotations

from drf_spectacular.utils import extend_schema
from rest_framework.permissions import AllowAny
from rest_framework.response import Response
from rest_framework.views import APIView

from .serializers import SiteConfigSerializer
from .site_config import site_config


class SiteConfigView(APIView):
    """``GET /api/v1/config/`` - public, read-only, no session required.

    ``AllowAny`` because every page that shows the site name or the terms
    renders for signed-out visitors too; requiring a session would make the
    terms page fail for exactly the people who have not agreed to anything yet.

    ``authentication_classes`` is left at the default, for the same reason
    ``SessionView`` leaves it: the answer must not change shape depending on
    whether a session cookie happened to arrive. There is one payload, and a
    signed-in operator gets the same bytes as an anonymous visitor - asserted
    in ``core/tests/api/test_config.py``, because "public" is the kind of
    property that quietly stops being true.

    The response carries no caching headers of its own. It is cheap (a settings
    read and a constant) and the useful cache lifetime is a deployment
    decision; a hard-coded ``max-age`` here would outlive a configuration
    change and show stale terms.
    """

    permission_classes = [AllowAny]

    @extend_schema(
        responses={200: SiteConfigSerializer},
        description=(
            "Public deployment configuration: site name, campus, contact "
            "channel, terms, privacy notice, trade rules, and the per-listing "
            "image limit. Text fields are plain text and are empty when this "
            "deployment has not configured them."
        ),
    )
    def get(self, request):
        return Response(SiteConfigSerializer(site_config()).data)
