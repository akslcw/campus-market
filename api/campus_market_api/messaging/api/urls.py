from __future__ import annotations

from django.urls import path

from .views import ConversationDetailView
from .views import ConversationListCreateView
from .views import ConversationReadView
from .views import MessageListCreateView

app_name = "messaging"

urlpatterns = [
    path(
        "conversations/", ConversationListCreateView.as_view(), name="conversation-list"
    ),
    path(
        "conversations/<uuid:pk>/",
        ConversationDetailView.as_view(),
        name="conversation-detail",
    ),
    path(
        "conversations/<uuid:pk>/messages/",
        MessageListCreateView.as_view(),
        name="message-list",
    ),
    path(
        "conversations/<uuid:pk>/read/",
        ConversationReadView.as_view(),
        name="conversation-read",
    ),
]
