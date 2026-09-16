"""Routing for the account API surface."""

from django.urls import resolve
from django.urls import reverse


def test_session():
    assert reverse("api_v1:users:session") == "/api/v1/session/"
    assert resolve("/api/v1/session/").view_name == "api_v1:users:session"


def test_profile():
    assert reverse("api_v1:users:profile") == "/api/v1/profile/"
    assert resolve("/api/v1/profile/").view_name == "api_v1:users:profile"


def test_every_v1_route_lives_under_the_one_prefix():
    """One mount point, so the SPA proxies a single path.

    ``/_allauth/`` sits outside it on purpose: it is allauth's own surface, and
    rewriting its paths under ``/api/v1/`` would mean re-deriving allauth's URL
    configuration instead of using it.
    """
    for name in ("api_v1:users:session", "api_v1:users:profile"):
        assert reverse(name).startswith("/api/v1/")
