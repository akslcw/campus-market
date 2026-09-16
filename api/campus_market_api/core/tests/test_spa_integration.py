"""What has to be true for the SPA on 5173 to read and write through this API.

Three separate things, each of which failed at least once while the two halves
were being joined, and each of which fails *quietly* - a browser that cannot
read the CSRF cookie, or an origin Django does not trust, produces a generic
"CSRF verification failed" page rather than anything naming the cause:

* the CSRF cookie must be readable by the SPA's own JavaScript,
* a write must be accepted from the SPA's origin and refused without a token,
* the development settings must actually point mail links and origin trust at
  the dev server.

Two of those are properties of ``config.settings.local``, which the test suite
never imports - it runs under ``config.settings.test``. A test can therefore
pass here while a developer's ``local`` settings are wrong, so the last class
reads the real development settings in a subprocess.
"""

from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path

import pytest
from django.conf import settings
from django.test import Client
from django.test import override_settings

pytestmark = pytest.mark.django_db

SESSION_URL = "/api/v1/session/"
PROFILE_URL = "/api/v1/profile/"

SPA_ORIGIN = "http://127.0.0.1:5173"
SPA_BASE_URL = "http://127.0.0.1:5173"


class TestTheCsrfCookieIsReadableByTheClient:
    """``apiFetch`` reads ``csrftoken`` from ``document.cookie`` before every write.

    That only works if the cookie is not ``HttpOnly``. The attribute is read off
    the parsed ``Set-Cookie`` the server actually sent - ``response.cookies`` is
    built from the wire header, so the ``httponly`` flag is present here exactly
    as the browser would see it. (A test client's *cookie jar* would not do:
    ``Client.cookies`` hands back ``HttpOnly`` cookies like any other, so a jar
    assertion would pass with the setting either way. ``response.headers`` is no
    good either - the client moves ``Set-Cookie`` out of the header mapping.)
    """

    def test_the_csrf_cookie_is_not_marked_httponly(self, client):
        response = client.get(SESSION_URL)

        morsel = response.cookies["csrftoken"]
        assert morsel.value, "the session endpoint did not set a CSRF cookie"
        assert morsel["httponly"] is not True, (
            "The CSRF cookie is HttpOnly, so the SPA cannot read it and every "
            "write will fail with a 403 it cannot recover from. See the note "
            "on CSRF_COOKIE_HTTPONLY in config/settings/base.py."
        )

    @override_settings(CSRF_COOKIE_HTTPONLY=True)
    def test_that_assertion_would_notice_the_attribute(self, client):
        """Proves the check above discriminates rather than always passing.

        Without this, an assertion written against a field that is simply
        never populated would look identical to a correct one.
        """
        response = client.get(SESSION_URL)

        assert response.cookies["csrftoken"]["httponly"] is True

    def test_the_token_in_the_body_also_validates(self, client, verified_user):
        """The body token is a second, equally usable route to the same check.

        It is not the same *string* as the cookie - Django returns a masked
        token from ``get_token`` while the cookie holds the unmasked secret -
        so equality would be the wrong assertion and would pin an implementation
        detail. What matters is that a client which cannot read the cookie still
        has a token that works, which is what this drives through a real write.
        """
        client = Client(enforce_csrf_checks=True)
        client.force_login(verified_user)
        token = client.get(SESSION_URL).json()["csrfToken"]

        response = client.patch(
            PROFILE_URL,
            data=json.dumps({"nickname": "Wen"}),
            content_type="application/json",
            HTTP_ORIGIN=self_host_origin(),
            HTTP_X_CSRFTOKEN=token,
        )

        assert response.status_code == 200, response.content


def self_host_origin() -> str:
    """The origin Django considers the request's own, under the test client."""
    return "http://testserver"


class TestAWriteFromTheSpaOrigin:
    """CSRF is enforced here, as it is in deployment.

    The default ``client`` fixture is constructed with CSRF checks *disabled*,
    so nothing else in the suite would notice if the mechanism stopped working.
    These requests carry a real ``Origin`` header, which is what the vite proxy
    produces: the browser only ever talks to 5173, and vite rewrites the host,
    so Django sees an Origin that is not its own.
    """

    def _client(self, verified_user):
        client = Client(enforce_csrf_checks=True)
        client.force_login(verified_user)
        return client

    def _token(self, client) -> str:
        return client.get(SESSION_URL).json()["csrfToken"]

    def _patch(self, client, *, origin, token=None):
        headers = {"HTTP_ORIGIN": origin}
        if token is not None:
            headers["HTTP_X_CSRFTOKEN"] = token
        return client.patch(
            PROFILE_URL,
            data=json.dumps({"nickname": "Wen"}),
            content_type="application/json",
            **headers,
        )

    def test_a_write_from_a_trusted_origin_is_accepted(self, verified_user):
        """Trusting the SPA's origin is what makes the proxy's writes work.

        The trust is granted here rather than taken from the environment: the
        suite runs under ``config.settings.test``, which - like production, where
        the SPA and API share an origin - has no entry for 5173. That the
        *development* settings do add one is asserted separately, against the
        real module, in ``TestTheDevelopmentSettingsPointAtTheSpa``. Between
        them the two cover the whole chain: the setting is what decides, and the
        dev settings set it.
        """
        client = self._client(verified_user)

        with override_settings(CSRF_TRUSTED_ORIGINS=[SPA_ORIGIN]):
            response = self._patch(client, origin=SPA_ORIGIN, token=self._token(client))

        assert response.status_code == 200, response.content

    def test_the_same_write_without_the_token_is_refused(self, verified_user):
        """The token is load-bearing, not decoration."""
        response = self._patch(self._client(verified_user), origin=SPA_ORIGIN)

        assert response.status_code == 403, response.content

    def test_a_foreign_origin_is_refused_even_with_a_valid_token(
        self,
        verified_user,
    ):
        """The point of the check: a token alone is not authorisation.

        This is the case that decides whether ``CSRF_TRUSTED_ORIGINS`` has to
        list the SPA. If this ever starts returning 200, the origin check has
        stopped running and the setting is doing nothing.
        """
        client = self._client(verified_user)

        response = self._patch(
            client,
            origin="http://127.0.0.1:9999",
            token=self._token(client),
        )

        assert response.status_code == 403, response.content

    def test_an_origin_matching_the_host_needs_no_trusted_origins_entry(
        self,
        verified_user,
    ):
        """Why production needs no entry, recorded as a test.

        Same-origin is verified from the request's own host, which is the case
        the SPA is served under once it is built into the deployment.
        """
        client = self._client(verified_user)

        response = self._patch(
            client,
            origin=self_host_origin(),
            token=self._token(client),
        )

        assert response.status_code == 200, response.content


PROBE = """
import json
from django.conf import settings

print(json.dumps({
    "FRONTEND_BASE_URL": settings.FRONTEND_BASE_URL,
    "HEADLESS_FRONTEND_URLS": settings.HEADLESS_FRONTEND_URLS,
    "CSRF_TRUSTED_ORIGINS": list(settings.CSRF_TRUSTED_ORIGINS),
    "CSRF_COOKIE_HTTPONLY": settings.CSRF_COOKIE_HTTPONLY,
    "DEBUG": settings.DEBUG,
}))
"""


@pytest.fixture(scope="module")
def dev_settings() -> dict:
    """The values ``config.settings.local`` really produces.

    A subprocess rather than ``importlib`` in-process: pytest has already
    configured ``django.conf.settings`` as ``config.settings.test``, and
    reloading a settings module underneath a running Django is a good way to
    produce a result that describes neither configuration.

    The module-level read is intentional - it is the whole point that this
    exercises the import order between ``base`` and ``local``, which is what
    went wrong the first time (base derived the link mapping from its own empty
    production default before local supplied the dev one).
    """
    environment = {
        **os.environ,
        "DJANGO_SETTINGS_MODULE": "config.settings.local",
    }
    # A stray value from the surrounding shell would mask the defaults this is
    # meant to be checking, so the ones under test are removed first.
    for name in ("FRONTEND_BASE_URL", "HEADLESS_FRONTEND_URLS"):
        environment.pop(name, None)

    completed = subprocess.run(  # noqa: S603 - fixed argv, no shell, our own interpreter
        [sys.executable, "-c", PROBE],
        cwd=Path(settings.BASE_DIR),
        env=environment,
        capture_output=True,
        text=True,
        timeout=60,
        check=False,
    )
    assert completed.returncode == 0, completed.stderr
    return json.loads(completed.stdout)


class TestTheDevelopmentSettingsPointAtTheSpa:
    def test_mail_links_go_to_the_dev_server_not_to_allauths_own_pages(
        self,
        dev_settings,
    ):
        """A missing mapping silently falls back to allauth's own templates.

        ``HEADLESS_ONLY`` is False, so nothing raises - the only symptom is a
        mail whose link opens a page the SPA does not have. Asserting the link
        itself is what makes that visible.
        """
        assert dev_settings["FRONTEND_BASE_URL"] == SPA_BASE_URL
        assert dev_settings["HEADLESS_FRONTEND_URLS"] == {
            "account_confirm_email": f"{SPA_BASE_URL}/verify-email?key={{key}}",
            "account_reset_password_from_key": (
                f"{SPA_BASE_URL}/reset-password?key={{key}}"
            ),
            "account_reset_password": f"{SPA_BASE_URL}/forgot-password",
            "account_signup": f"{SPA_BASE_URL}/register",
        }

    def test_the_token_bearing_links_use_the_query_parameter_the_views_read(
        self,
        dev_settings,
    ):
        """The SPA reads ``route.query.key``; a path segment would be ignored.

        Both token-bearing flows are checked, because they are separate entries
        in the mapping and only one of them being wrong is easy to miss.
        """
        urls = dev_settings["HEADLESS_FRONTEND_URLS"]
        for flow in ("account_confirm_email", "account_reset_password_from_key"):
            assert "?key={key}" in urls[flow], (flow, urls[flow])
            assert "{key}" not in urls[flow].split("?")[0], (flow, urls[flow])

    def test_the_spa_origin_is_trusted(self, dev_settings):
        """Without this the proxy's rewritten Host makes every write a 403."""
        assert SPA_ORIGIN in dev_settings["CSRF_TRUSTED_ORIGINS"]
        assert "http://localhost:5173" in dev_settings["CSRF_TRUSTED_ORIGINS"]

    def test_the_csrf_cookie_is_readable_under_the_dev_settings_too(self, dev_settings):
        assert dev_settings["CSRF_COOKIE_HTTPONLY"] is False

    def test_the_probe_really_loaded_the_development_module(self, dev_settings):
        """Guards the guard: ``DEBUG`` is True only in ``local``.

        Without this, a settings-module typo that made the probe load ``base``
        would turn the assertions above into a check of the production defaults
        while still reporting a pass.
        """
        assert dev_settings["DEBUG"] is True
