"""Liveness and readiness probes (contract: ``/health/live/``, ``/health/ready/``).

They are mounted at the site root rather than under ``/api/v1/`` because the
orchestrator that calls them does not know about API versions, and they must
not be part of the versioned surface that a client's generated SDK picks up.

The two probes answer different questions and must not be merged:

* **live** - "is this process still able to respond?" A live probe that touched
  the database would turn a database outage into a container restart loop.
* **ready** - "should this process receive traffic?" That *is* a dependency
  question, so it opens a database connection and a cache connection and
  reports which one failed.
"""

from __future__ import annotations

from drf_spectacular.utils import extend_schema
from rest_framework import status
from rest_framework.permissions import AllowAny
from rest_framework.response import Response
from rest_framework.views import APIView


class HealthLiveView(APIView):
    permission_classes = [AllowAny]
    authentication_classes: list = []

    @extend_schema(responses={200: None}, auth=[])
    def get(self, request):
        return Response({"status": "ok"})


class HealthReadyView(APIView):
    permission_classes = [AllowAny]
    authentication_classes: list = []

    @extend_schema(responses={200: None, 503: None}, auth=[])
    def get(self, request):
        # Imported inside the request on purpose. The readiness probe exists to
        # report a broken database or cache, so the module has to be importable
        # - and ``/health/live/`` has to answer - while both are unreachable.
        # At module scope these two imports would take the whole health module
        # down with them, including the liveness endpoint whose entire job is to
        # not depend on anything.
        from django.core.cache import cache  # noqa: PLC0415
        from django.db import connection  # noqa: PLC0415

        problems: dict[str, str] = {}
        try:
            with connection.cursor() as cursor:
                cursor.execute("SELECT 1")
                cursor.fetchone()
        except Exception as exc:  # noqa: BLE001 - reported, not swallowed
            problems["database"] = type(exc).__name__
        try:
            cache.set("health:ready", "1", timeout=5)
            if cache.get("health:ready") != "1":
                problems["cache"] = "read-back mismatch"
        except Exception as exc:  # noqa: BLE001 - reported, not swallowed
            problems["cache"] = type(exc).__name__

        body = {
            "status": "ok" if not problems else "unavailable",
            "problems": problems,
        }
        code = (
            status.HTTP_200_OK if not problems else status.HTTP_503_SERVICE_UNAVAILABLE
        )
        return Response(body, status=code)
