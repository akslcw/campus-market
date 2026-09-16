"""The account flow, driven through allauth's real headless API.

Nothing here calls allauth internals directly. The point of using the headless
endpoints is that the flow under test is the flow a browser will drive: signup,
the verification mail, the verification link, login, logout, password reset.
A test that called ``EmailAddress.objects.create(verified=True)`` would assert
that the database works, not that an account can be created.

Reading the response shapes
---------------------------
The headless API answers 401 in two quite different situations, and the tests
below lean on the distinction:

* **401 with ``data.flows``** - "authentication required". This is what a
  *successful* signup returns when verification is mandatory, because signup
  does not sign the user in.
* **400 with ``data.errors``** - a validation failure.

So the 401 is a statement about the *session the request ends with*, not about
whether the action succeeded. ``email/verify`` and ``password/reset`` behave the
same way: they return 401 while having confirmed the address / replaced the
password, because ``LOGIN_ON_EMAIL_CONFIRMATION`` is off and neither endpoint
signs anyone in. Every test below therefore proves the outcome from the
database, the mailbox or a follow-up request, and treats the status code as a
description of the session only.

Both shapes carry ``meta.is_authenticated``, which is the only reliable way to
ask "did this request leave a session behind".
"""

from __future__ import annotations

import re
import urllib.parse

import pytest
from allauth.account.models import EmailAddress
from django.core import mail
from django.urls import reverse
from pytest_django.asserts import assertRedirects

from campus_market_api.users.models import User

pytestmark = pytest.mark.django_db

SIGNUP_URL = "/_allauth/browser/v1/auth/signup"
LOGIN_URL = "/_allauth/browser/v1/auth/login"
SESSION_URL = "/_allauth/browser/v1/auth/session"
# S105 reads the variable *name*, not the value: both of these are URL paths.
PASSWORD_REQUEST_URL = "/_allauth/browser/v1/auth/password/request"  # noqa: S105
PASSWORD_RESET_URL = "/_allauth/browser/v1/auth/password/reset"  # noqa: S105
EMAIL_VERIFY_URL = "/_allauth/browser/v1/auth/email/verify"

PASSWORD = "correct-horse-battery-42"  # noqa: S105


def _link_token(message: str, marker: str) -> str:
    """Return the decoded token from the mail link containing ``marker``.

    The link is the **SPA's**, not allauth's: ``HEADLESS_FRONTEND_URLS`` points
    these flows at the frontend, so the token travels as a ``key`` *query
    parameter* - ``http://127.0.0.1:5173/verify-email?key=...`` - and not as the
    ``/accounts/confirm-email/<token>/`` path segment allauth falls back to when
    no frontend URL is configured. An earlier version of this helper read the
    path segment, which was right only while that setting was empty; the
    assertion below is what makes the difference visible instead of silently
    matching nothing.

    allauth percent-encodes a query-parameter token rather than path-quoting
    it, so the text in the mail is *not* the value to hand back. The browser
    decodes ``route.query.key`` for the SPA; a test scraping the message has to
    do the same, or the API refuses it with ``invalid_or_expired_key``.
    ``parse_qs`` performs that decode.
    """
    match = re.search(
        rf"https?://[^\s\"'<>]*{re.escape(marker)}[^\s\"'<>]*",
        message,
    )
    assert match, f"no link containing {marker!r} in the message"
    link = match.group(0)
    params = urllib.parse.parse_qs(urllib.parse.urlparse(link).query)
    assert "key" in params, (
        f"link {link!r} carries no 'key' query parameter - is "
        "HEADLESS_FRONTEND_URLS still configured?"
    )
    token = params["key"][0]
    assert token, f"link {link!r} has an empty key"
    return token


def _signup(client, email: str = "student@example.com"):
    return client.post(
        SIGNUP_URL,
        data={"email": email, "password": PASSWORD},
        content_type="application/json",
    )


def _login(client, email: str = "student@example.com"):
    return client.post(
        LOGIN_URL,
        data={"email": email, "password": PASSWORD},
        content_type="application/json",
    )


def _verify(client, user: User) -> None:
    """Give ``user`` a verified primary address, the way the mail link would."""
    EmailAddress.objects.create(
        user=user,
        email=user.email,
        verified=True,
        primary=True,
    )


class TestSignup:
    def test_signup_creates_an_unverified_account_and_sends_one_mail(self, client):
        response = _signup(client, "Student@Example.com")

        # Not 200: with ACCOUNT_EMAIL_VERIFICATION = "mandatory" signup does not
        # sign anyone in, so allauth answers "authentication required" and names
        # the pending step. The account is created regardless, which is why the
        # database assertions below are the meaningful ones.
        assert response.status_code == 401, response.content
        assert response.json()["meta"]["is_authenticated"] is False
        pending = [
            f for f in response.json()["data"]["flows"] if f["id"] == "verify_email"
        ]
        assert pending, "the signup response named no verify_email flow"
        assert pending[0]["is_pending"] is True

        user = User.objects.get()
        # The address is normalised, so the stored login identifier and the one
        # the user typed are the same account rather than two.
        assert user.email == "student@example.com"
        assert user.nickname == ""

        address = EmailAddress.objects.get(user=user)
        assert address.verified is False
        assert len(mail.outbox) == 1
        assert mail.outbox[0].to == ["student@example.com"]

    def test_signup_email_is_a_link_mode_verification_mail(self, client):
        _signup(client)
        body = mail.outbox[0].body
        # Assert the link points at the SPA and carries the token, so a
        # regression that quietly stops configuring HEADLESS_FRONTEND_URLS
        # (and sends users to allauth's own page instead of /verify-email)
        # fails here rather than in the browser.
        assert "http://127.0.0.1:5173/verify-email?key=" in body
        assert _link_token(body, "/verify-email")

    def test_duplicate_email_is_refused_case_insensitively(self, client):
        User.objects.create_user(email="student@example.com", password=PASSWORD)
        response = _signup(client, "STUDENT@example.com")

        # The important property is not the status code but that the second
        # signup is *indistinguishable* from the first: no extra account, and
        # the same 401-with-pending-verification body a fresh signup returns.
        # Trying to sign up as someone else therefore reveals nothing about
        # whether that account exists.
        assert response.status_code == 401
        assert User.objects.count() == 1
        fresh = _signup(client, "another@example.com")
        assert response.json()["data"]["flows"] == fresh.json()["data"]["flows"]

        # The existing owner is told, so an impostor cannot silently probe.
        assert [m.subject for m in mail.outbox] == [
            "[Campus Market API] Account Already Exists",
            "[Campus Market API] Please Confirm Your Email Address",
        ]

    def test_signup_never_stores_the_password_in_the_clear(self, client):
        _signup(client)
        user = User.objects.get()
        assert PASSWORD not in user.password
        assert user.check_password(PASSWORD)


class TestVerificationIsMandatory:
    """What the delegation asked to be established from the official flow."""

    def test_unverified_account_cannot_log_in(self, client):
        User.objects.create_user(email="student@example.com", password=PASSWORD)
        response = _login(client)

        # ACCOUNT_EMAIL_VERIFICATION = "mandatory" installs a login stage that
        # blocks the sign-in rather than letting it through with a warning. The
        # refusal arrives as a flow list, not as a validation error, and carries
        # no user object - so nothing about the account leaks either.
        assert response.status_code == 401
        assert response.json()["meta"]["is_authenticated"] is False
        assert "user" not in response.json()["data"]
        assert any(
            f["id"] == "verify_email" and f["is_pending"]
            for f in response.json()["data"]["flows"]
        )

    def test_verified_account_can_log_in(self, client):
        user = User.objects.create_user(email="student@example.com", password=PASSWORD)
        _verify(client, user)

        response = _login(client)
        assert response.status_code == 200, response.content
        assert response.json()["data"]["user"]["email"] == "student@example.com"
        assert response.json()["meta"]["is_authenticated"] is True

    def test_verifying_the_link_marks_the_address_and_allows_login(self, client):
        _signup(client)
        key = _link_token(mail.outbox[0].body, "/verify-email")

        response = client.post(
            EMAIL_VERIFY_URL,
            data={"key": key},
            content_type="application/json",
        )
        # 401, because verification does not sign the user in - the request ends
        # anonymous. It is not a failure: the row below is the proof.
        assert response.json()["meta"]["is_authenticated"] is False
        assert EmailAddress.objects.get().verified is True

        # The end-to-end claim: the link in the mail is sufficient to unlock
        # login. Asserting only the EmailAddress row would not show that.
        assert _login(client).status_code == 200

    def test_a_garbage_verification_key_changes_nothing(self, client):
        _signup(client)
        response = client.post(
            EMAIL_VERIFY_URL,
            data={"key": "not-a-real-key"},
            content_type="application/json",
        )
        assert response.status_code == 400
        assert EmailAddress.objects.get().verified is False

    def test_login_on_confirmation_is_off(self, settings):
        """Recorded explicitly: the confirmation link must not sign anyone in.

        If this setting flipped to True, following a verification link from a
        shared machine would leave a live session behind.
        """
        from allauth.account import app_settings

        assert app_settings.LOGIN_ON_EMAIL_CONFIRMATION is False


class TestSession:
    def test_anonymous_session_endpoint_answers_without_a_user(self, client):
        response = client.get(SESSION_URL)
        assert response.status_code == 401
        assert response.json()["meta"]["is_authenticated"] is False

    def test_logout_ends_the_session(self, client, verified_user):
        client.force_login(verified_user)
        assert client.get(SESSION_URL).json()["meta"]["is_authenticated"] is True

        response = client.delete(SESSION_URL)
        # allauth answers the deletion with "authentication required", since by
        # then there is no session left to describe.
        assert response.status_code == 401
        assert client.get(SESSION_URL).json()["meta"]["is_authenticated"] is False


class TestPasswordReset:
    def test_reset_request_and_reset(self, client):
        user = User.objects.create_user(email="student@example.com", password=PASSWORD)
        _verify(client, user)

        response = client.post(
            PASSWORD_REQUEST_URL,
            data={"email": "student@example.com"},
            content_type="application/json",
        )
        assert response.status_code == 200, response.content
        assert len(mail.outbox) == 1

        key = _link_token(mail.outbox[0].body, "/reset-password")
        new_password = "a-different-passphrase-7"  # noqa: S105
        response = client.post(
            PASSWORD_RESET_URL,
            data={"key": key, "password": new_password},
            content_type="application/json",
        )
        # Again 401-means-anonymous, not 401-means-failed: the password below
        # is what proves the reset went through.
        assert response.json()["meta"]["is_authenticated"] is False

        user.refresh_from_db()
        assert user.check_password(new_password)
        assert not user.check_password(PASSWORD)

    def test_reset_for_an_unknown_address_does_not_reveal_that_it_is_unknown(
        self,
        client,
    ):
        response = client.post(
            PASSWORD_REQUEST_URL,
            data={"email": "nobody@example.com"},
            content_type="application/json",
        )

        # The response is byte-for-byte the same 200 a known address gets, so
        # the endpoint is not an account-existence oracle.
        assert response.status_code == 200
        assert response.json() == {"status": 200}
        assert User.objects.count() == 0

        # Upstream does send a mail - but the "Unknown Account" notice, not a
        # reset link. That is allauth's default (EMAIL_UNKNOWN_ACCOUNTS = True)
        # and it is deliberate: the person who typed their address is told they
        # have no account, while whoever asked learns nothing from the reply.
        # Asserting on the subject and the absence of a token is what makes the
        # distinction, since asserting an empty mailbox would be asserting
        # against upstream behaviour rather than against the leak.
        assert len(mail.outbox) == 1
        assert mail.outbox[0].subject == "[Campus Market API] Unknown Account"
        # The reset link's shape now that HEADLESS_FRONTEND_URLS points at the
        # SPA: the token is the `key` query parameter, so its presence anywhere
        # in the notice would be the leak.
        assert "key=" not in mail.outbox[0].body

    def test_password_recovery_does_not_double_as_address_verification(self, client):
        """A reset link is sent to an unverified address - and must not verify it.

        Upstream sends the link regardless of ``EmailAddress.verified``, and
        that is defensible: the token is delivered only to the mailbox, so
        using it proves control of that mailbox just as clicking a
        confirmation link does. What must *not* happen is the reset quietly
        flipping ``verified`` to True, because "this person can read the
        mailbox" and "this person has been through verification" are the two
        distinct gates the rest of the project keys on. A user who resets
        their password still has to confirm their address before they can
        trade.
        """
        user = User.objects.create_user(email="student@example.com", password=PASSWORD)
        EmailAddress.objects.create(
            user=user,
            email=user.email,
            verified=False,
            primary=True,
        )
        client.post(
            PASSWORD_REQUEST_URL,
            data={"email": "student@example.com"},
            content_type="application/json",
        )
        key = _link_token(mail.outbox[0].body, "/reset-password")
        new_password = "a-different-passphrase-7"  # noqa: S105
        client.post(
            PASSWORD_RESET_URL,
            data={"key": key, "password": new_password},
            content_type="application/json",
        )

        user.refresh_from_db()
        assert user.check_password(new_password)
        assert EmailAddress.objects.get(user=user).verified is False


class TestAdminEntryPoint:
    def test_anonymous_admin_visit_goes_through_allauth(self, client, settings):
        # Two hops, and the first one is Django admin's own login view. That
        # first hop is why the headed allauth URLs have to stay mounted:
        # admin's login redirects to settings.LOGIN_URL, and if nothing served
        # an allauth login page the admin would be unreachable.
        response = client.get(reverse("admin:index"))
        assertRedirects(
            response,
            "/admin/login/?next=" + reverse("admin:index"),
            fetch_redirect_response=False,
        )
        assertRedirects(
            client.get(response["Location"]),
            reverse(settings.LOGIN_URL) + "?next=" + reverse("admin:index"),
            fetch_redirect_response=False,
        )
