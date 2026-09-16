"""Session bootstrap and profile.

``GET /api/v1/session/`` is **not** a login endpoint. Authentication is
allauth's headless API (``POST /_allauth/browser/v1/auth/login``), and this
project does not implement a second one: a parallel auth path would be a way
around the MFA login stage, which is the mechanism that forces TOTP on
operators. All this endpoint does is tell an already-authenticated client who
it is and hand it a CSRF token to use for writes.
"""

from __future__ import annotations

from django.middleware.csrf import get_token
from drf_spectacular.utils import extend_schema
from rest_framework.permissions import AllowAny
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from .serializers import ProfileSerializer
from .serializers import SessionEnvelopeSerializer
from .serializers import SessionUserSerializer


class SessionView(APIView):
    """``GET /api/v1/session/`` - public, answers ``null`` when signed out.

    ``AllowAny`` is what makes it public. ``authentication_classes`` is left
    alone deliberately: emptying it would make DRF hand the view an
    ``AnonymousUser`` even when a valid session cookie arrives, so the endpoint
    could never report a signed-in caller and the client would render the
    signed-out state on every page load.
    """

    permission_classes = [AllowAny]

    @extend_schema(
        responses={200: SessionEnvelopeSerializer},
        description=(
            "Returns `{user: null, csrfToken: ...}` for an anonymous caller, so "
            "the client can render the signed-out state without treating a 401 "
            "as an error. Calling it also sets the CSRF cookie, which is what "
            "the client reads before its first write."
        ),
    )
    def get(self, request):
        user = request.user
        serialized = None
        if user is not None and user.is_authenticated:
            serialized = SessionUserSerializer(user).data
        return Response({"user": serialized, "csrfToken": get_token(request)})


class ProfileView(APIView):
    """``GET``/``PATCH /api/v1/profile/`` - the caller's own nickname."""

    permission_classes = [IsAuthenticated]

    @extend_schema(responses={200: ProfileSerializer})
    def get(self, request):
        return Response(ProfileSerializer(request.user).data)

    @extend_schema(request=ProfileSerializer, responses={200: ProfileSerializer})
    def patch(self, request):
        serializer = ProfileSerializer(
            request.user,
            data=request.data,
            partial=True,
        )
        serializer.is_valid(raise_exception=True)
        serializer.save()
        return Response(serializer.data)
