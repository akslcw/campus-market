"""The ASGI entry point now serves a real realtime surface.

S3-01 replaced the scaffold's "refuse every websocket" stub with a
ProtocolTypeRouter: HTTP goes to the Django ASGI app, websocket upgrades go
through session authentication and the notification consumer. This module only
asserts what can be checked without a database or browser: that the app is a
router with both halves and that the realtime route S3-01 owns is registered.

Behavioural checks (session auth, strict Origin, group fan-out, revocation) live
in ``campus_market_api/messaging/tests/test_consumers.py``, where a real session
and a real channel layer exist.
"""

from __future__ import annotations

from channels.routing import ProtocolTypeRouter

from config import routing
from config.asgi import application


def test_the_asgi_application_has_http_and_websocket_halves():
    assert isinstance(application, ProtocolTypeRouter)
    assert "http" in application.application_mapping
    assert "websocket" in application.application_mapping


def test_the_realtime_route_is_registered_under_ws_notifications():
    route = routing.websocket_urlpatterns[0]
    pattern = getattr(route, "pattern", None)
    route_string = str(pattern) if pattern is not None else ""
    assert "ws/notifications/" in route_string


def test_there_is_no_echo_protocol_module():
    """The scaffold's ping/pong stub is gone; there is nothing to discover."""
    import importlib.util

    assert importlib.util.find_spec("config.websocket") is None
