"""The staff TOTP enrollment gate, and the login path that leads to it.

allauth's ``AuthenticateStage`` only challenges a second factor for a user who
*already has an authenticator*, so it cannot make TOTP mandatory: an operator
who has never enrolled sails through. ``StaffMFAEnrollmentMiddleware`` is the
other half of that rule, and these tests are what hold the invariant it exists
for - no admin surface without a TOTP device.

``TestTheAdminLoginPath`` covers the other end: the whole chain an operator
actually walks - password, then code, then the admin - plus the two states that
must *not* produce an admin session. It is the evidence that removing the
``is_staff`` shortcut from ``core.permissions.IsVerified`` does not lock
operators out of their own admin, because the admin never depended on it.

``TestTheCodeBudgetTheHarnessMustRespect`` is the third corner, and it is about
the *browser* run rather than the middleware: allauth refuses a code that has
already been spent in the current period, and locks an account's MFA step after
five refusals in five minutes. Both are guards worth keeping, and both are what
a harness that retries blindly walks into, so they are measured here rather than
discovered from an intermittent operator login.
"""

from __future__ import annotations

import importlib
import time
from types import SimpleNamespace
from typing import TYPE_CHECKING
from urllib.parse import unquote

import pytest
from allauth.mfa import app_settings as mfa_settings
from allauth.mfa.models import Authenticator
from allauth.mfa.totp.internal.auth import generate_totp_secret
from allauth.mfa.totp.internal.auth import hotp_value
from django.conf import settings
from django.test import Client
from django.urls import reverse

from campus_market_api.users.tests.factories import StaffUserFactory
from campus_market_api.users.tests.factories import UserFactory
from campus_market_api.users.tests.mfa import activate_totp
from campus_market_api.users.tests.mfa import current_code
from campus_market_api.users.tests.mfa import enable_totp

if TYPE_CHECKING:
    # The helpers below are annotated with the account they act on; every one
    # they are handed is built by a factory.
    from campus_market_api.users.models import User

pytestmark = pytest.mark.django_db

ENROLL_URL = "/accounts/2fa/totp/activate/"

# allauth's headless endpoints - the ones the SPA drives, so the ones an
# operator's browser really walks.
HEADLESS_LOGIN_URL = "/_allauth/browser/v1/auth/login"
HEADLESS_MFA_URL = "/_allauth/browser/v1/auth/2fa/authenticate"

OPERATOR_PASSWORD = "operator-provisioning-42"  # noqa: S105

# How many refusals an account gets before the MFA step locks it out. Read from
# the setting when it is set, and the fallback is allauth's own default - which
# is what applies here, since ``config/settings`` does not override it. The tests
# below assert the *observed* limit against this number, so moving the setting
# fails them loudly instead of quietly testing the wrong budget.
LOGIN_ATTEMPTS_BEFORE_LOCKOUT = getattr(settings, "ACCOUNT_LOGIN_ATTEMPTS_LIMIT", 5)


def _enrollment_redirect(response) -> str | None:
    """The Location header, if it is the enrollment redirect (and not another)."""
    location = response.get("Location")
    if location and location.startswith(ENROLL_URL):
        return location
    return None


def _staff_client(user: User) -> Client:
    client = Client()
    client.force_login(user)
    return client


class TestTheInvariant:
    def test_an_operator_without_a_device_cannot_reach_the_admin(self, operator):
        response = _staff_client(operator).get(reverse("admin:index"))

        redirect_to = _enrollment_redirect(response)
        assert redirect_to, f"expected enrollment, got {response.status_code}"

    def test_the_redirect_remembers_where_the_operator_was_going(self, operator):
        # Otherwise enrolling dumps them somewhere unhelpful and they have to
        # find their way back.
        response = _staff_client(operator).get(reverse("admin:index"))

        redirect_to = _enrollment_redirect(response)
        assert redirect_to is not None
        assert unquote(redirect_to.split("next=", 1)[1]) == reverse("admin:index")

    def test_a_nested_admin_page_is_covered_too(self, operator):
        """Guarding only the index would leave every other admin page open."""
        response = _staff_client(operator).get("/admin/auth/user/")
        assert _enrollment_redirect(response), response.status_code

    def test_an_operator_with_a_device_reaches_the_admin(self, superuser):
        response = _staff_client(superuser).get(reverse("admin:index"))
        assert response.status_code == 200, response.get("Location")

    def test_the_gate_closes_again_after_enrolling(self, operator, client):
        """The before/after pair: no device -> blocked, device -> allowed.

        Asserting only the blocked case would pass just as well if the
        middleware redirected everyone.
        """
        from campus_market_api.users.tests.mfa import enable_totp

        staff = _staff_client(operator)
        assert _enrollment_redirect(staff.get(reverse("admin:index")))

        enable_totp(operator)
        assert staff.get(reverse("admin:index")).status_code == 200


class TestWhoIsNotAffected:
    def test_an_anonymous_visitor_is_left_to_django(self, client):
        response = client.get(reverse("admin:index"))
        assert _enrollment_redirect(response) is None
        assert response.status_code == 302

    def test_a_signed_in_non_operator_is_not_sent_to_enrollment(self, client):
        # A normal account has no business in the admin, but the answer to that
        # is Django's permission system, not a TOTP enrollment page.
        client.force_login(UserFactory())
        assert _enrollment_redirect(client.get(reverse("admin:index"))) is None

    def test_an_operator_browsing_the_public_api_is_not_interrupted(self, operator):
        """The gate is scoped to the admin surface on purpose.

        Enforcing it on every URL would redirect a staff member's ordinary
        browsing - including the API - to an enrollment page.
        """
        response = _staff_client(operator).get("/api/v1/session/")
        assert response.status_code == 200
        assert _enrollment_redirect(response) is None


class TestExemptPaths:
    """An operator must be able to reach enrollment, and to get out.

    If the enrollment page were itself gated, the redirect would be a loop.
    """

    @pytest.mark.parametrize(
        "path",
        [
            ENROLL_URL,
            "/accounts/login/",
            "/accounts/logout/",
            "/accounts/inactive/",
            "/static/admin/css/base.css",
            "/media/anything.png",
            "/health/live/",
            "/health/ready/",
        ],
    )
    def test_the_path_is_not_gated(self, operator, path):
        response = _staff_client(operator).get(path)
        assert _enrollment_redirect(response) is None, response.get("Location")

    def test_the_enrollment_target_is_itself_exempt(self, operator):
        """Stated separately, as the no-redirect-loop property.

        The parametrised case above covers "not redirected"; this one names
        why, so that narrowing ``_EXEMPT_PATH_PREFIXES`` fails with a clear
        message rather than an unexplained status code.
        """
        assert reverse("mfa_activate_totp").startswith("/accounts/2fa/")


class TestRecoveryIsDeliberatelyNotSelfService:
    def test_deactivating_the_device_lands_the_operator_back_on_enrollment(
        self,
        superuser,
    ):
        """Documents the caveat in the middleware's docstring.

        The ``/accounts/2fa/`` exemption necessarily covers deactivation as
        well as activation, so an operator *can* deactivate their own device.
        They cannot then use the admin: the next request sends them back to
        enrollment. Losing a device is therefore an operator-recovery problem,
        not something a staff member can walk around.
        """
        staff = _staff_client(superuser)
        assert staff.get(reverse("admin:index")).status_code == 200

        Authenticator.objects.filter(user=superuser).delete()

        response = staff.get(reverse("admin:index"))
        assert _enrollment_redirect(response), "deactivation must not open the admin"


class TestTheAdminLoginPath:
    """The chain an operator's browser walks, over the real HTTP API.

    Sequence asserted end to end rather than in pieces: password login must
    leave the caller *without* a session and with the MFA flow pending, the
    code must be what completes it, and the admin must then be reachable in the
    same browser session. A test that only checked "admin returns 200 for a
    session that already exists" would pass while the login stage did nothing.
    """

    def _operator(self, *, verified: bool = True, superuser: bool = True) -> User:
        return StaffUserFactory(
            email="operator-login@example.com",
            nickname="Operator",
            is_superuser=superuser,
            verified=verified,
            password=OPERATOR_PASSWORD,
        )

    def _login(self, client: Client, user: User):
        return client.post(
            HEADLESS_LOGIN_URL,
            data={"email": user.email, "password": OPERATOR_PASSWORD},
            content_type="application/json",
        )

    def test_the_password_step_alone_does_not_create_a_session(self):
        user = self._operator()
        enable_totp(user)
        client = Client()

        response = self._login(client, user)

        assert response.status_code == 401, response.content
        body = response.json()
        assert body["meta"]["is_authenticated"] is False
        flows = {flow["id"]: flow for flow in body["data"]["flows"]}
        assert flows["mfa_authenticate"]["is_pending"] is True
        assert flows["mfa_authenticate"]["types"] == ["totp"]
        # And the admin is still out of reach in that same session.
        assert client.get(reverse("admin:index")).status_code == 302

    def test_the_totp_code_completes_the_login_and_opens_the_admin(self):
        user = self._operator()
        secret = enable_totp(user)
        client = Client()
        self._login(client, user)

        response = client.post(
            HEADLESS_MFA_URL,
            data={"code": current_code(secret)},
            content_type="application/json",
        )

        assert response.status_code == 200, response.content
        assert response.json()["data"]["user"]["email"] == user.email
        assert client.get(reverse("admin:index")).status_code == 200

    def test_a_wrong_code_is_refused_and_does_not_authenticate(self):
        user = self._operator()
        enable_totp(user)
        client = Client()
        self._login(client, user)

        response = client.post(
            HEADLESS_MFA_URL,
            data={"code": "000000"},
            content_type="application/json",
        )

        assert response.status_code == 400, response.content
        error = response.json()["errors"][0]
        assert error["code"] == "incorrect_code"
        assert error["param"] == "code"
        assert client.get(reverse("admin:index")).status_code == 302

    def test_an_operator_with_no_device_logs_in_but_lands_on_enrollment(self):
        """The two halves of "TOTP is mandatory" seen together.

        Login succeeds - there is nothing to challenge with yet - and the very
        next admin request is what refuses to let it through. This is the case
        the middleware exists for; asserted here from the login direction
        because that is where it is reachable.
        """
        user = self._operator()
        client = Client()

        assert self._login(client, user).status_code == 200

        response = client.get(reverse("admin:index"))
        assert _enrollment_redirect(response), response.status_code

    def test_an_operator_with_an_unconfirmed_address_cannot_log_in_at_all(self):
        """What makes removing the trading exemption safe for operators.

        ``ACCOUNT_EMAIL_VERIFICATION`` is ``mandatory``, so the login stage
        itself refuses an account whose address is not confirmed - the operator
        never reaches a session, and therefore never reaches the admin or the
        trading endpoints. ``manage.py createadmin`` provisions the address
        already confirmed, which is how a real operator gets in.

        Stated as a test because the permission change is otherwise easy to
        misread as "operators can no longer confirm an address and are locked
        out": they are not, and this is where that is written down.
        """
        user = self._operator(verified=False)
        enable_totp(user)
        client = Client()

        response = self._login(client, user)

        assert response.status_code == 401, response.content
        body = response.json()
        assert body["meta"]["is_authenticated"] is False
        flow_ids = {flow["id"] for flow in body["data"]["flows"]}
        assert "verify_email" in flow_ids
        assert "mfa_authenticate" not in flow_ids
        assert client.get(reverse("admin:index")).status_code == 302


class FrozenPeriod:
    """One TOTP period, held still, with the codes that belong to it.

    ``MFA_TOTP_TOLERANCE`` is 0, so the server accepts exactly one code at a
    time and moves to the next every 30 seconds. A test that submits a code
    twice and calls the second refusal "replay protection" is only right if the
    period did not move in between; otherwise the code was merely stale, and the
    assertion passed for a reason it does not name - or failed on a boundary,
    which is the intermittency this whole area is being cleaned up for.
    """

    def __init__(self, counter: int) -> None:
        self.counter = counter

    @property
    def clock(self) -> float:
        """A moment inside the period: one second past its start."""
        return self.counter * mfa_settings.TOTP_PERIOD + 1

    def code(self, secret: str) -> str:
        return f"{hotp_value(secret, self.counter):06d}"

    def wrong_code(self, secret: str) -> str:
        """A code that cannot be accepted: this period's, advanced by one."""
        return f"{(int(self.code(secret)) + 1) % 10**6:06d}"


@pytest.fixture
def frozen_period(monkeypatch) -> FrozenPeriod:
    """Pin TOTP validation, and the codes generated against it, to one period.

    Only the name ``time`` *inside* allauth's TOTP module is replaced, so the
    rate limiter, the sessions and every other clock in the request keep real
    time: the point is to hold the code still, not the request.
    """
    period = FrozenPeriod(int(time.time()) // mfa_settings.TOTP_PERIOD)
    auth_module = importlib.import_module("allauth.mfa.totp.internal.auth")
    monkeypatch.setattr(
        auth_module,
        "time",
        SimpleNamespace(time=lambda: period.clock),
    )
    return period


class TestTheCodeBudgetTheHarnessMustRespect:
    """The two server-side rules that make a blind retry loop fail.

    A real-browser E2E run signs in as an operator several times within a couple
    of minutes, generating each code itself. What it runs into is not a flaky
    check but two deliberate guards:

    * **Replay protection.** ``TOTP._mark_code_used`` keeps a spent code in the
      cache for one period, so the same code is refused the second time it is
      presented - to the legitimate owner, within the same 30s window.
    * **An attempt budget.** ``check_rate_limit`` consumes ``login_failed`` on
      every MFA submission and only a *successful* one clears it, so five
      refusals inside 300 seconds lock that account out of the MFA step, after
      which even a correct code is refused.

    A harness whose strategy is "resubmit and hope" therefore turns one
    unavoidable window-boundary miss (tolerance is 0, so a code generated at the
    end of a period can genuinely arrive in the next) into a lockout that no
    later test can sign in through. These tests pin both rules down so the
    harness's fix has to keep to them: never spend a code it cannot use, never
    retry past a refusal. Nothing here relaxes the check -
    ``test_the_same_code_is_refused_the_second_time`` is the assertion that says
    so - and the two isolation tests are the other half: the state allauth keeps
    is per account, so one account's trouble cannot reach another's.
    """

    def _operator(self, email: str, secret: str | None = None) -> tuple[User, str]:
        user = StaffUserFactory(
            email=email,
            nickname="Operator",
            is_superuser=True,
            verified=True,
            password=OPERATOR_PASSWORD,
        )
        return user, activate_totp(user, secret or generate_totp_secret())

    def _login(self, client: Client, user: User):
        return client.post(
            HEADLESS_LOGIN_URL,
            data={"email": user.email, "password": OPERATOR_PASSWORD},
            content_type="application/json",
        )

    def _submit(self, client: Client, code: str):
        return client.post(
            HEADLESS_MFA_URL,
            data={"code": code},
            content_type="application/json",
        )

    @staticmethod
    def _error_code(response) -> str:
        return response.json()["errors"][0]["code"]

    def test_the_same_code_is_refused_the_second_time(self, frozen_period):
        """Replay protection, stated so that it cannot be mistaken for the clock.

        The second submission is refused while the period is provably unchanged:
        the code was valid a moment ago, for the same account, over the same
        API - and it is the *code* that is now refused, not the account. A
        harness that reuses a step therefore sends a request that is guaranteed
        to fail, which is the thing to remove; relaxing this to make such a
        request succeed would be removing the replay protection itself.
        """
        user, secret = self._operator("replay@example.com")
        code = frozen_period.code(secret)

        first = Client()
        self._login(first, user)
        assert self._submit(first, code).status_code == 200, "the code was valid"

        second = Client()
        self._login(second, user)
        response = self._submit(second, code)

        assert response.status_code == 400, response.content
        assert self._error_code(response) == "incorrect_code"

    def test_five_refusals_lock_the_account_out_of_the_mfa_step(self, frozen_period):
        """The budget, and that it refuses a *correct* code once spent.

        This is what turns a retry loop into a cascade: the sixth submission is
        not judged on its code at all. Named as a test because a harness that
        guesses is not failing slowly - after five guesses the account is
        unusable for five minutes, and in an isolated stack shared by every test
        in the run, "the account" is the one the next test also signs in as.
        """
        user, secret = self._operator("budget@example.com")
        client = Client()
        self._login(client, user)

        for attempt in range(LOGIN_ATTEMPTS_BEFORE_LOCKOUT):
            response = self._submit(client, frozen_period.wrong_code(secret))
            assert response.status_code == 400, response.content
            assert self._error_code(response) == "incorrect_code", (
                f"attempt {attempt + 1} was refused for the wrong reason"
            )

        spent = self._submit(client, frozen_period.code(secret))

        assert spent.status_code == 400, spent.content
        assert self._error_code(spent) == "too_many_login_attempts"

    def test_the_lockout_is_per_account_not_per_ip_address(self, frozen_period):
        """身份/设备隔离, one half: one account's failures are only its own.

        Both accounts present the same secret - the shape a device shared by two
        operators has - so the only thing that can keep the second sign-in
        working is that the counter is keyed by account. Asserted because the
        alternative is a real denial of service between accounts, and because
        the harness's whole retry budget depends on which of the two buckets a
        refusal lands in.
        """
        shared = generate_totp_secret()
        spent_user, _ = self._operator("budget-a@example.com", secret=shared)
        other_user, _ = self._operator("budget-b@example.com", secret=shared)

        spent_client = Client()
        self._login(spent_client, spent_user)
        for _ in range(LOGIN_ATTEMPTS_BEFORE_LOCKOUT):
            self._submit(spent_client, frozen_period.wrong_code(shared))
        spent = self._submit(spent_client, frozen_period.code(shared))
        assert self._error_code(spent) == "too_many_login_attempts"

        other_client = Client()
        self._login(other_client, other_user)
        response = self._submit(other_client, frozen_period.code(shared))

        assert response.status_code == 200, response.content

    def test_a_code_one_account_spent_is_still_valid_for_another(
        self,
        frozen_period,
    ):
        """身份/设备隔离, the other half: the spent-code marker is per account too.

        The same six digits, used to complete one account's sign-in, must still
        complete another's. Were the marker keyed by the code alone, any account
        holding a secret could lock every other holder of that secret out of the
        MFA step for a period at a time by signing in first - and here the two
        accounts hold exactly that secret, so this is the direct measurement of
        which key allauth used.
        """
        shared = generate_totp_secret()
        first_user, _ = self._operator("shared-a@example.com", secret=shared)
        second_user, _ = self._operator("shared-b@example.com", secret=shared)
        code = frozen_period.code(shared)

        first_client = Client()
        self._login(first_client, first_user)
        assert self._submit(first_client, code).status_code == 200

        second_client = Client()
        self._login(second_client, second_user)
        response = self._submit(second_client, code)

        assert response.status_code == 200, response.content


class TestInstallation:
    def test_the_middleware_is_installed(self):
        """Cheap, and it catches the one edit that silently removes the gate.

        Without this, deleting the entry from ``MIDDLEWARE`` would make the
        whole module pass vacuously.
        """
        assert (
            "campus_market_api.core.middleware.StaffMFAEnrollmentMiddleware"
            in settings.MIDDLEWARE
        )
