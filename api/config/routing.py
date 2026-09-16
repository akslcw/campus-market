"""WebSocket routing for the realtime surface.

Kept separate from ``asgi.py`` so the routing (and, through it, the consumer
and its model imports) is only evaluated after ``get_asgi_application()`` has
populated the app registry. The one route in S3-01 is the hint channel; the
consumer pushes resource ids / sequence numbers only.
"""

from django.urls import path

from campus_market_api.messaging.consumers import NotificationConsumer

websocket_urlpatterns = [
    path("ws/notifications/", NotificationConsumer.as_asgi()),
]
