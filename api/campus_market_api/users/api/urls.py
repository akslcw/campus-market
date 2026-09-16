from __future__ import annotations

from django.urls import path

from .views import ProfileView
from .views import SessionView

app_name = "users"

urlpatterns = [
    path("session/", SessionView.as_view(), name="session"),
    path("profile/", ProfileView.as_view(), name="profile"),
]
