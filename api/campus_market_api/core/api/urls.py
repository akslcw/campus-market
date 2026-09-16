"""Routes owned by ``core``.

Mounted under ``/api/v1/`` by ``config.api_router``. There is one route today;
the namespace exists so the next cross-app endpoint (the health probes are
deliberately *not* here - they sit at the site root, outside the versioned
surface) lands in the same place.
"""

from __future__ import annotations

from django.urls import path

from .views import SiteConfigView

app_name = "core"

urlpatterns = [
    path("config/", SiteConfigView.as_view(), name="site-config"),
]
