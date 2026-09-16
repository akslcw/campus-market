"""Account serialisers for the project's own API.

Authentication itself is allauth's headless API; these serialisers only cover
the two things the project owns: the session bootstrap the web client reads on
load, and the nickname profile.
"""

from __future__ import annotations

from allauth.account.utils import has_verified_email
from rest_framework import serializers

from campus_market_api.users.models import NICKNAME_MAX_LENGTH
from campus_market_api.users.models import User


class SessionUserSerializer(serializers.ModelSerializer):
    """Who the caller is, for ``GET /api/v1/session/``.

    ``email`` is included because this is the caller's *own* record - the
    public-facing seller representation is ``listings.SellerSerializer``, which
    uses ``display_name`` and never the address.

    ``email_verified`` and ``state`` are reported separately and are **not**
    derived from the existence of a session. Mandatory verification means an
    unverified account cannot usually sign in at all, so "has a session" looks
    like a safe proxy for "is verified" - right up to the moment it is not:
    verification can be revoked after a session was established, or the address
    changed to one nobody has confirmed. A client that inferred it from the
    login would then show a verified account as verified while the server
    refuses its writes.

    The two fields are the two legs the server actually enforces (see
    ``core.permissions.IsVerifiedActiveUser``): trading eligibility is
    ``email_verified and state == "ACTIVE"``, for every role. They are reported
    as facts rather than as a pre-computed ``can_trade`` so that the client can
    say *which* one is missing - "confirm your email" and "this account is
    suspended" need different screens.
    """

    email_verified = serializers.SerializerMethodField()

    class Meta:
        model = User
        fields = ["id", "email", "nickname", "is_staff", "state", "email_verified"]
        read_only_fields = fields

    def get_email_verified(self, obj: User) -> bool:
        """Whether the account has a confirmed address - the fact, role-blind.

        This is the same predicate ``IsVerified`` applies to every account
        (including operators: operator status is not a substitute for
        confirming an address), so ``email_verified and state == "ACTIVE"``
        reproduces the server's trading gate exactly. Reporting the fact rather
        than the gate is what lets the client tell the two legs apart.

        ``has_verified_email`` is allauth's own predicate; it is the same query
        ``IsVerified`` runs, and ``test_accounts_flow`` pins that the two
        agree, so a change in allauth's notion of "verified" cannot silently
        make the session disagree with the gate.
        """
        return has_verified_email(obj)


class SessionEnvelopeSerializer(serializers.Serializer):
    """The body of ``GET /api/v1/session/``: ``{user, csrfToken}``.

    The endpoint does not answer with the user object alone, and documenting it
    as if it did is worse than not documenting it: a generated client would
    read ``id`` off the response and find a nesting level it was not told
    about. ``csrfToken`` is the token the client echoes as ``X-CSRFToken`` on
    its first write, which is the reason the endpoint is called on load even
    when the visitor is signed out.
    """

    user = SessionUserSerializer(allow_null=True)
    csrfToken = serializers.CharField(  # noqa: N815 - the wire name, not a Python name
        help_text=(
            "The CSRF token to echo as the X-CSRFToken header on writes. "
            "Present for anonymous callers too."
        ),
    )


class ProfileSerializer(serializers.ModelSerializer):
    """``GET``/``PATCH /api/v1/profile/``.

    Only the nickname is writable. Changing an email address has to go through
    verification of the new address and re-verification of the old one, which
    is allauth's flow - allowing a direct write here would let an account move
    to an unverified address that nobody has confirmed and keep trading.
    """

    class Meta:
        model = User
        fields = ["id", "email", "nickname"]
        read_only_fields = ["id", "email"]

    def validate_nickname(self, value: str) -> str:
        value = value.strip()
        if not value:
            raise serializers.ValidationError("A nickname is required.")
        if len(value) > NICKNAME_MAX_LENGTH:
            raise serializers.ValidationError(
                f"A nickname can be at most {NICKNAME_MAX_LENGTH} characters.",
            )
        return value
