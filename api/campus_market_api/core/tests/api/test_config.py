"""``GET /api/v1/config/``.

Two kinds of test here, and the second kind is the point:

* that the endpoint answers, is public, and reports what the deployment
  configured; and
* that it reports **nothing else**. A public endpoint built from settings is
  one careless line away from publishing a secret, and the failure is silent -
  the response is still 200 and still looks like configuration. The negative
  tests below are what make that line fail loudly: the payload is an exact key
  set, and a value placed in an unrelated setting is asserted *not* to appear.
"""

from __future__ import annotations

import pytest
from django.conf import settings
from django.test import override_settings

from campus_market_api.listings.models import MAX_LISTING_IMAGES
from campus_market_api.users.tests.factories import StaffUserFactory
from campus_market_api.users.tests.factories import UserFactory

pytestmark = pytest.mark.django_db

CONFIG_URL = "/api/v1/config/"

# The whole public surface, spelled out. Adding a field to the payload without
# adding it here fails the exact-key-set test, which is the intended friction:
# publishing a new value should be a deliberate edit to a list somebody reads.
PUBLIC_FIELDS = frozenset(
    {
        "site_name",
        "campus_name",
        "contact",
        "terms",
        "privacy",
        "trade_rules",
        "max_images_per_listing",
    },
)

CONFIGURED = {
    "SITE_NAME": "校园集市",
    "CAMPUS_NAME": "示例大学 · 东校区",
    "SITE_CONTACT": "market@example.invalid",
    # The fullwidth comma is the point: this value is Chinese prose, and the
    # assertion is that it survives settings -> payload byte for byte.
    "SITE_TERMS": "线下面交，平台不收款。\n请当面验货。",  # noqa: RUF001
    "SITE_PRIVACY": "公开资料不含邮箱。\n私有内容仅授权成员可见。",
    "SITE_TRADE_RULES": "禁止交易违禁品。",
}


class TestWhatItAnswers:
    def test_an_anonymous_visitor_can_read_it(self, client):
        """Public on purpose: the terms page renders for signed-out visitors."""
        response = client.get(CONFIG_URL)

        assert response.status_code == 200, response.content
        assert set(response.json()) == PUBLIC_FIELDS

    def test_every_text_field_is_blank_when_unconfigured(self, client):
        """The honest default, and the one the project actually ships.

        The project has no terms, privacy notice or contact address of its own.
        Blank means "not configured"; the client is required to say so rather
        than have the server invent a campus policy.
        """
        with override_settings(
            SITE_NAME="",
            CAMPUS_NAME="",
            SITE_CONTACT="",
            SITE_TERMS="",
            SITE_PRIVACY="",
            SITE_TRADE_RULES="",
        ):
            body = client.get(CONFIG_URL).json()

        for field in PUBLIC_FIELDS - {"max_images_per_listing"}:
            assert body[field] == "", field

    def test_a_configured_deployment_reports_its_own_values(self, client):
        """Configurability, checked field by field.

        Distinct values per setting, so a swapped mapping (``terms`` returning
        the privacy text) fails instead of looking plausible.
        """
        with override_settings(**CONFIGURED):
            body = client.get(CONFIG_URL).json()

        assert body["site_name"] == CONFIGURED["SITE_NAME"]
        assert body["campus_name"] == CONFIGURED["CAMPUS_NAME"]
        assert body["contact"] == CONFIGURED["SITE_CONTACT"]
        assert body["terms"] == CONFIGURED["SITE_TERMS"]
        assert body["privacy"] == CONFIGURED["SITE_PRIVACY"]
        assert body["trade_rules"] == CONFIGURED["SITE_TRADE_RULES"]

    def test_the_text_is_returned_verbatim_including_line_breaks(self, client):
        """Plain text, not HTML: no escaping, no markup, newlines kept.

        The client renders it escaped with ``white-space: pre-wrap``, so an
        operator's paragraph breaks have to survive the round trip - and an
        ampersand must arrive as an ampersand, not as ``&amp;``.
        """
        text = "A & B <not a tag>\nsecond line"
        with override_settings(SITE_TERMS=text):
            body = client.get(CONFIG_URL).json()

        assert body["terms"] == text

    def test_the_image_limit_is_the_domains_own_number(self, client):
        """Published from ``listings.models``, not from a second setting.

        The form needs it before it uploads; the domain constant is what the
        submit-time check enforces, so publishing anything else would let the
        two disagree.
        """
        body = client.get(CONFIG_URL).json()

        assert body["max_images_per_listing"] == MAX_LISTING_IMAGES
        assert isinstance(body["max_images_per_listing"], int)


class TestTheSameAnswerForEveryone:
    """The payload must not vary by who is asking.

    "Public" is the kind of property that quietly stops being true - a field
    added for operators, a branch on ``is_staff`` - so the equality is asserted
    rather than assumed. A session cookie arriving must not change the bytes.
    """

    @pytest.mark.parametrize("factory", [UserFactory, StaffUserFactory])
    def test_a_signed_in_caller_gets_byte_identical_configuration(
        self,
        client,
        factory,
    ):
        with override_settings(**CONFIGURED):
            anonymous = client.get(CONFIG_URL).content

            client.force_login(factory(verified=True))
            signed_in = client.get(CONFIG_URL).content

        assert signed_in == anonymous


class TestWhatItRefuses:
    def test_it_is_not_writable(self, client):
        """No write side at all.

        Changing the terms everyone sees is a deployment action; an API for it
        would be a way to edit user-visible policy with none of the review the
        rest of the system applies.
        """
        response = client.post(CONFIG_URL, data={}, content_type="application/json")

        assert response.status_code == 405, response.content
        assert response.json()["code"] == "method_not_allowed"

    @pytest.mark.parametrize("method", ["put", "patch", "delete"])
    def test_the_other_write_methods_are_refused_the_same_way(self, client, method):
        response = getattr(client, method)(CONFIG_URL, data={})

        assert response.status_code == 405, response.content
        assert response.json()["code"] == "method_not_allowed"

    def test_a_public_read_starts_no_session_and_sets_no_cookie(self, client):
        """Reading the site name must not be the thing that gives you a cookie.

        Otherwise a page that needs no session would hand one out, and the
        client's "am I signed in?" question would depend on a request it did
        not think was about authentication.
        """
        response = client.get(CONFIG_URL)

        assert response.cookies == {}
        assert "sessionid" not in response.cookies


class TestWhatItMustNotLeak:
    """The negative half. These are the tests that would catch a mistake."""

    def test_the_payload_is_exactly_the_documented_fields(self, client):
        """No field is published by accident.

        ``site_config()`` builds the payload from an explicit allowlist, so a
        new deployment setting does not join the API on its own. This is the
        assertion that notices if that changes to, say, a ``vars(settings)``
        sweep.
        """
        body = client.get(CONFIG_URL).json()

        assert set(body) == PUBLIC_FIELDS
        assert len(body) == len(PUBLIC_FIELDS)

    def test_no_setting_value_leaks_through_an_unrelated_field(self, client):
        """A distinctive value in a *different* setting must not surface.

        Checked against the raw bytes, so it also covers a value that arrived
        somewhere unexpected inside a larger string.
        """
        canary = "canary-9d1f-do-not-publish"
        with override_settings(
            SECRET_KEY=canary,
            EMAIL_HOST=canary,
            DATABASE_URL=f"postgres://{canary}@127.0.0.1:5432/db",
            REDIS_URL=f"redis://127.0.0.1:6379/0?password={canary}",
            SITE_NAME="",
        ):
            body = client.get(CONFIG_URL).content.decode()

        assert canary not in body
        assert canary != settings.SECRET_KEY  # override really applied

    def test_no_internal_key_name_appears_in_the_payload(self, client):
        """The keys are the contract's, not the settings module's.

        A field named ``SITE_TERMS`` or ``DEBUG`` would tell an anonymous
        visitor how the deployment is wired, which is not theirs to know.
        """
        body = client.get(CONFIG_URL).content.decode()

        for leak in ("SITE_", "SECRET", "DEBUG", "DATABASE", "REDIS", "ALLOWED_HOSTS"):
            assert leak not in body, leak

    def test_a_missing_configuration_setting_is_an_error_not_a_blank(
        self,
        client,
        monkeypatch,
    ):
        """The endpoint reads settings directly, so a typo must not be silent.

        Deliberately asserts the failure mode: with the setting attribute gone,
        the request raises rather than quietly returning an empty field that
        looks like "unconfigured".

        ``monkeypatch.delattr`` rather than ``del settings.X`` - the deletion
        has to be undone, or every later test in the session inherits the
        missing attribute.
        """
        monkeypatch.delattr(settings, "SITE_TRADE_RULES")

        with pytest.raises(AttributeError):
            client.get(CONFIG_URL)
