"""The ``/api/v1/`` router.

Each app contributes its own sub-router under its own namespace, so a reverse
lookup names both the version and the owner of the route
(``api_v1:uploads:upload-content``). The version prefix is in the namespace on
purpose: when ``v2`` arrives, every v1 URL keeps resolving to the v1 view
without a search-and-replace through the codebase.
"""

from __future__ import annotations

from django.urls import include
from django.urls import path

app_name = "api_v1"

urlpatterns = [
    path(
        "",
        include("campus_market_api.core.api.urls", namespace="core"),
    ),
    path(
        "",
        include("campus_market_api.users.api.urls", namespace="users"),
    ),
    path(
        "",
        include("campus_market_api.uploads.api.urls", namespace="uploads"),
    ),
    path(
        "",
        include("campus_market_api.listings.api.urls", namespace="listings"),
    ),
    path(
        "",
        include("campus_market_api.messaging.api.urls", namespace="messaging"),
    ),
]
