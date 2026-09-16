"""
ASGI config for Campus Market API project.

The application is a ProtocolTypeRouter: plain HTTP goes to the Django ASGI
application, and websocket upgrades go through session authentication and
origin / membership checks in ``config.routing``. ``get_asgi_application()`` is
called before ``config.routing`` is imported, because that import pulls in the
consumer, which in turn imports models that need the app registry to be ready.
"""

import os
import sys
from pathlib import Path

from django.core.asgi import get_asgi_application

# This allows easy placement of apps within the interior
# campus_market_api directory.
BASE_DIR = Path(__file__).resolve(strict=True).parent.parent
sys.path.append(str(BASE_DIR / "campus_market_api"))

# If DJANGO_SETTINGS_MODULE is unset, default to the local settings
os.environ.setdefault("DJANGO_SETTINGS_MODULE", "config.settings.local")

# Populate Django before the websocket routing import resolves models.
django_asgi_app = get_asgi_application()

# isort: off - these must import after get_asgi_application(), not at module top.
from channels.auth import AuthMiddlewareStack  # noqa: E402
from channels.routing import ProtocolTypeRouter  # noqa: E402
from channels.routing import URLRouter  # noqa: E402

import config.routing  # noqa: E402

# isort: on


application = ProtocolTypeRouter(
    {
        "http": django_asgi_app,
        "websocket": AuthMiddlewareStack(
            URLRouter(config.routing.websocket_urlpatterns),
        ),
    },
)
