"""``/api/v1/session/`` and ``/api/v1/profile/``.

These two endpoints are all the project owns on top of allauth. The session
endpoint exists so the web client can ask "who am I" on page load without
treating a 401 as an error; the profile endpoint owns the nickname. Neither is
an authentication endpoint - login is allauth's headless API, and the tests
below assert that this surface does not quietly grow into a second one.
"""

from __future__ import annotations

import pytest
from allauth.account.models import EmailAddress
from django.urls import NoReverseMatch
from django.urls import reverse

from campus_market_api.listings.models import ListingCondition
from campus_market_api.listings.tests.factories import make_category
from campus_market_api.users.models import NICKNAME_MAX_LENGTH
from campus_market_api.users.models import UserState
from campus_market_api.users.tests.factories import UserFactory

pytestmark = pytest.mark.django_db

SESSION_URL = "/api/v1/session/"
PROFILE_URL = "/api/v1/profile/"
LISTINGS_URL = "/api/v1/listings/"


def _post_listing(client):
    """Make a listing through the endpoint the client actually calls.

    Deliberately not a listings test: the write exists only as an oracle for
    the session fields, so the payload is the minimum the serializer accepts.
    If a listings-side change makes this stop being a trading action, the
    assertion that reads its refusal code should fail rather than pass
    vacuously on a 400.
    """
    return client.post(
        LISTINGS_URL,
        data={
            "title": "Desk lamp",
            "description": "Works fine",
            "price_cents": 1200,
            "category": make_category().pk,
            "condition": ListingCondition.GOOD,
        },
        content_type="application/json",
    )


class TestSessionView:
    def test_anonymous_caller_gets_a_null_user_not_an_error(self, client):
        response = client.get(SESSION_URL)

        # 200 with an explicit null, so the client renders the signed-out state
        # without special-casing an error status on every page load.
        assert response.status_code == 200
        assert response.json()["user"] is None

    def test_the_response_carries_a_csrf_token(self, client):
        response = client.get(SESSION_URL)

        token = response.json()["csrfToken"]
        assert token
        # The cookie is the part a browser can actually read and echo back on
        # the next write, so its presence is the useful assertion.
        assert "csrftoken" in response.cookies or "csrftoken" in client.cookies

    def test_authenticated_caller_gets_its_own_record(self, auth_client, verified_user):
        response = auth_client.get(SESSION_URL)

        assert response.status_code == 200
        assert response.json()["user"] == {
            "id": verified_user.pk,
            "email": verified_user.email,
            "nickname": verified_user.nickname,
            "is_staff": False,
            "state": UserState.ACTIVE,
            "email_verified": True,
        }

    def test_it_reports_staff_status(self, client, operator):
        client.force_login(operator)
        assert client.get(SESSION_URL).json()["user"]["is_staff"] is True

    def test_it_never_describes_anyone_but_the_caller(self, client, verified_user):
        other = UserFactory()
        client.force_login(other)

        body = client.get(SESSION_URL).json()
        assert body["user"]["email"] == other.email
        assert verified_user.email not in str(body)

    def test_it_is_not_a_login_endpoint(self, client, verified_user):
        """Recorded as a guard, not a formality.

        If this view ever accepted credentials it would be a login path that
        bypasses allauth's login stages - which is what forces TOTP on
        operators. A 405 here is the shape of "this endpoint cannot sign anyone
        in", and it is worth failing loudly if that changes.
        """
        response = client.post(
            SESSION_URL,
            data={"email": verified_user.email, "password": "irrelevant"},
            content_type="application/json",
        )
        assert response.status_code == 405

    def test_it_is_reachable_without_authentication(self, client):
        # `AllowAny` plus no authentication classes: a stale or hostile session
        # cookie must not be able to turn this into a 500.
        client.cookies["sessionid"] = "not-a-real-session"
        assert client.get(SESSION_URL).status_code == 200


class TestSessionReportsTheVerificationAndStateAxes:
    """``email_verified`` and ``state`` are facts, not restatements of "logged in".

    The client used to treat ``authenticated`` as ``emailVerified``. Mandatory
    verification invites exactly that mistake: because an unverified account
    normally cannot sign in at all, "has a session" *looks* like a safe proxy -
    until a session outlives its verification, or an operator restricts an
    account that is still logged in. The states below are constructed directly,
    so the proxy cannot come back without a failure.
    """

    def test_an_unverified_account_still_reports_false(self, client, user):
        """The crux: authenticated, and ``email_verified`` is honestly False."""
        EmailAddress.objects.filter(user=user).update(verified=False)
        client.force_login(user)

        body = client.get(SESSION_URL).json()
        assert body["user"]["email_verified"] is False

    def test_a_verified_account_reports_true(self, auth_client):
        assert auth_client.get(SESSION_URL).json()["user"]["email_verified"] is True

    @pytest.mark.parametrize("state", [UserState.BANNED, UserState.DEACTIVATED])
    def test_a_restricted_account_reports_its_state(self, client, verified_user, state):
        """Reported even though the session cookie is still perfectly valid.

        A restriction takes effect on the next request rather than by expiring
        sessions, so being told is the only way the client can find out.
        """
        verified_user.state = state
        verified_user.save(update_fields=["state"])
        client.force_login(verified_user)

        assert client.get(SESSION_URL).json()["user"]["state"] == state

    def test_both_axes_travel_together_for_a_healthy_account(self, auth_client):
        body = auth_client.get(SESSION_URL).json()["user"]
        assert body["state"] == UserState.ACTIVE
        assert body["email_verified"] is True

    @pytest.mark.parametrize(
        ("verified", "state", "expected_code"),
        [
            # Each refusal has its own code so the client can say *which* gate
            # closed rather than a generic "you cannot do that".
            (False, UserState.ACTIVE, "email_not_verified"),
            (True, UserState.BANNED, "account_not_active"),
            # Both closed: verification is reported first, because it is the one
            # the user can act on. Pinned here rather than left to chance, since
            # the client picks its message from this code.
            (False, UserState.BANNED, "email_not_verified"),
        ],
    )
    def test_the_reported_axes_are_the_ones_the_server_enforces(
        self,
        client,
        verified_user,
        verified,
        state,
        expected_code,
    ):
        """The reported values are checked against a real write, not just read.

        This is what makes the two fields usable: a client that sees
        ``email_verified: false`` can promise the write will be refused with
        ``email_not_verified``. Reading ``core.permissions`` alone would not
        show that the endpoint the client actually calls is wired to it.
        """
        EmailAddress.objects.filter(user=verified_user).update(verified=verified)
        verified_user.state = state
        verified_user.save(update_fields=["state"])
        client.force_login(verified_user)

        reported = client.get(SESSION_URL).json()["user"]
        assert reported == {
            "id": verified_user.pk,
            "email": verified_user.email,
            "nickname": verified_user.nickname,
            "is_staff": False,
            "state": state,
            "email_verified": verified,
        }

        response = _post_listing(client)
        assert response.status_code == 403, response.content
        assert response.json()["code"] == expected_code

    def test_the_field_is_not_a_copy_of_the_login_stage(self, client, verified_user):
        """``force_login`` skips the verification stage; the field is still honest.

        That is how a session comes to exist for an account the login stage
        would have turned away, which is the case a "there is a session, so it
        must be verified" implementation gets wrong.
        """
        EmailAddress.objects.filter(user=verified_user).update(verified=False)
        client.force_login(verified_user)

        assert client.get(SESSION_URL).json()["user"]["email_verified"] is False


class TestProfileView:
    def test_anonymous_callers_are_refused(self, client):
        response = client.get(PROFILE_URL)
        # 403 rather than 401: the only configured authenticator is
        # SessionAuthentication, which has no WWW-Authenticate header to send.
        assert response.status_code == 403

    def test_it_returns_the_callers_own_profile(self, auth_client, verified_user):
        response = auth_client.get(PROFILE_URL)

        assert response.status_code == 200
        assert response.json() == {
            "id": verified_user.pk,
            "email": verified_user.email,
            "nickname": verified_user.nickname,
        }

    def test_nickname_can_be_changed(self, auth_client, verified_user):
        response = auth_client.patch(
            PROFILE_URL,
            data={"nickname": "  Wen  "},
            content_type="application/json",
        )

        assert response.status_code == 200, response.content
        assert response.json()["nickname"] == "Wen"
        verified_user.refresh_from_db()
        # Stored stripped, and reflected in the public display name.
        assert verified_user.nickname == "Wen"
        assert verified_user.display_name == "Wen"

    @pytest.mark.parametrize("blank", ["", "   ", "\t\n"])
    def test_a_blank_nickname_is_refused(self, auth_client, blank):
        response = auth_client.patch(
            PROFILE_URL,
            data={"nickname": blank},
            content_type="application/json",
        )
        assert response.status_code == 400
        body = response.json()
        # The contract's envelope: {code, detail, fields}.
        assert body["code"] == "validation_error"
        assert "nickname" in body["fields"]

    def test_an_over_long_nickname_is_refused(self, auth_client):
        response = auth_client.patch(
            PROFILE_URL,
            data={"nickname": "x" * (NICKNAME_MAX_LENGTH + 1)},
            content_type="application/json",
        )
        assert response.status_code == 400
        assert "nickname" in response.json()["fields"]

    def test_the_email_address_is_not_writable_here(self, auth_client, verified_user):
        """A write must not be able to move the account to another address.

        Moving an address has to go through verification of the new one, which
        is allauth's flow. A direct write would leave the account pointing at
        an address nobody has confirmed while keeping whatever verified status
        the old one had.
        """
        response = auth_client.patch(
            PROFILE_URL,
            data={"email": "somewhere-else@example.com", "nickname": "Wen"},
            content_type="application/json",
        )

        assert response.status_code == 200, response.content
        verified_user.refresh_from_db()
        assert verified_user.email != "somewhere-else@example.com"

    def test_a_patch_cannot_edit_another_account(self, auth_client, verified_user):
        """There is no id in the route, so there is nothing to point elsewhere."""
        other = UserFactory()
        auth_client.patch(
            PROFILE_URL,
            data={"nickname": "NotTheirs"},
            content_type="application/json",
        )

        other.refresh_from_db()
        assert other.nickname != "NotTheirs"

    def test_an_unverified_account_may_still_set_its_nickname(
        self,
        unverified_client,
    ):
        """Verification gates *trading*, not profile fields.

        An account that has not confirmed its address can already browse and
        favourite; editing its own nickname is the same category of action.
        What it cannot do is list or buy, which is enforced on those endpoints.
        """
        response = unverified_client.patch(
            PROFILE_URL,
            data={"nickname": "Unverified"},
            content_type="application/json",
        )
        assert response.status_code == 200, response.content

    def test_a_banned_account_can_still_edit_its_profile(self, client):
        """A deliberate, documented gap rather than an accident.

        ``ProfileView`` is gated on ``IsAuthenticated`` only, so a banned
        account can still change its own nickname. Banning is about stopping
        trade and public presence, and both of those are enforced where they
        happen - listing writes, uploads, and the public visibility predicate
        all require ``state = ACTIVE``. This test exists so that the gap is a
        decision on record: if a later batch wants a ban to freeze the profile
        as well, this is the assertion that should change.
        """
        banned = UserFactory(state=UserState.BANNED)
        assert banned.is_active_for_trading is False

        client.force_login(banned)
        response = client.patch(
            PROFILE_URL,
            data={"nickname": "StillHere"},
            content_type="application/json",
        )
        assert response.status_code == 200, response.content
        banned.refresh_from_db()
        assert banned.nickname == "StillHere"
        # Banned, and still banned.
        assert banned.state == UserState.BANNED

    def test_it_does_not_accept_a_profile_id(self, auth_client, verified_user):
        response = auth_client.get(f"/api/v1/profile/{verified_user.pk}/")
        assert response.status_code == 404


def test_the_users_api_namespace_is_mounted():
    assert reverse("api_v1:users:session") == SESSION_URL
    assert reverse("api_v1:users:profile") == PROFILE_URL


def test_the_old_cookiecutter_user_endpoints_are_gone(client, auth_client, user):
    """The scaffold's ``/api/users/`` CRUD surface must not be reachable.

    It listed every account to any authenticated caller. The project never
    wanted that, and the replacement (this module) deliberately exposes only
    the caller's own record.
    """
    assert auth_client.get("/api/users/").status_code == 404
    assert auth_client.get(f"/api/users/{user.pk}/").status_code == 404
    # The scaffold's `api:` namespace is gone, so nothing resolves there.
    with pytest.raises(NoReverseMatch):
        reverse("api:user-list")
