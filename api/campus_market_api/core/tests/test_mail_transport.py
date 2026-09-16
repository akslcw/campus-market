"""The mail actually leaves the process.

Every other mail assertion in this suite reads ``mail.outbox``, which proves the
project *asks* for a message but says nothing about whether it can be delivered.
That gap matters for the account flow specifically: a signup whose verification
message never arrives is a dead end the user cannot get out of, and no amount of
inbox assertion would catch it.

So this connects to the real SMTP listener (Mailpit in the dev stack) and
confirms the message landed there. It is a hard requirement, not a skip: the
project already requires a real PostgreSQL and a real Valkey, and a suite that
silently stopped testing delivery would be worse than one that fails and says
why. Start the stack with ``docker compose -f compose.dev.yml up -d``.
"""

from __future__ import annotations

import json
import os
import re
import socket
import time
import urllib.error
import urllib.parse
import urllib.request
import uuid

import pytest
from allauth.account.models import EmailAddress
from django.core import mail
from django.test import override_settings

from campus_market_api.users.models import User
from config.settings import test as test_settings

# Defaults match compose.dev.yml's published ports, so a developer running the
# documented stack needs no extra configuration; CI publishes the same host
# ports so the two environments run identical commands. Overridable for anyone
# who has to place the service elsewhere.
SMTP_HOST = os.environ.get("CAMPUS_TEST_SMTP_HOST", "127.0.0.1")
SMTP_PORT = int(os.environ.get("CAMPUS_TEST_SMTP_PORT", "51025"))
MAILPIT_HTTP = os.environ.get(
    "CAMPUS_TEST_MAILPIT_HTTP",
    "http://127.0.0.1:58025",
)

pytestmark = pytest.mark.django_db


def smtp_backend_settings():
    return override_settings(
        EMAIL_BACKEND="django.core.mail.backends.smtp.EmailBackend",
        EMAIL_HOST=SMTP_HOST,
        EMAIL_PORT=SMTP_PORT,
        EMAIL_HOST_USER="",
        EMAIL_HOST_PASSWORD="",
        EMAIL_USE_TLS=False,
        EMAIL_USE_SSL=False,
    )


def require_smtp() -> None:
    """Fail with instructions rather than a connection traceback."""
    try:
        with socket.create_connection((SMTP_HOST, SMTP_PORT), timeout=2):
            return
    except OSError as exc:  # pragma: no cover - only on a misconfigured machine
        pytest.fail(
            f"No SMTP listener on {SMTP_HOST}:{SMTP_PORT} ({exc}). "
            "Start the dev services: "
            "docker compose -f compose.dev.yml up -d",
        )


def mailpit_messages(query: str) -> list[dict]:
    url = f"{MAILPIT_HTTP}/api/v1/search?query={urllib.parse.quote(query)}"
    try:
        # S310: the scheme is not attacker-controlled - ``MAILPIT_HTTP`` is the
        # loopback address of the local Mailpit this suite requires, and this
        # module only runs when ``REQUIRE_MAILPIT`` says the stack is up.
        with urllib.request.urlopen(url, timeout=5) as response:  # noqa: S310
            return json.load(response).get("messages", [])
    except (urllib.error.URLError, OSError) as exc:  # pragma: no cover
        pytest.fail(
            f"Could not reach the Mailpit API at {MAILPIT_HTTP} ({exc}). "
            "It is published on 127.0.0.1:58025 by compose.dev.yml.",
        )


def await_message(query: str, *, timeout: float = 5.0) -> dict:
    """Poll, because delivery is asynchronous even when it is local."""
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        messages = mailpit_messages(query)
        if messages:
            return messages[0]
        time.sleep(0.2)
    pytest.fail(f"The message matching {query!r} never arrived in Mailpit.")


def await_message_text(query: str, *, timeout: float = 5.0) -> tuple[dict, str]:
    """Return the arrived message together with the body the recipient would read.

    The search endpoint returns summaries only, so the body needs a second
    request. It is the decoded text *after* transfer encoding, which is exactly
    what a mail client renders - so a URL that a transfer encoding had folded
    across two lines would show up folded here too, rather than being silently
    reassembled and hiding the bug.
    """
    summary = await_message(query, timeout=timeout)
    url = f"{MAILPIT_HTTP}/api/v1/message/{summary['ID']}"
    try:
        # S310: same loopback Mailpit as ``mailpit_messages`` above.
        with urllib.request.urlopen(url, timeout=5) as response:  # noqa: S310
            detail = json.load(response)
    except (urllib.error.URLError, OSError) as exc:  # pragma: no cover
        pytest.fail(f"Could not read message {summary['ID']} from Mailpit ({exc}).")
    return summary, detail.get("Text", "")


def test_a_message_the_project_sends_reaches_the_mail_server():
    require_smtp()
    tag = uuid.uuid4().hex
    subject = f"[Campus Market API] transport probe {tag}"

    with smtp_backend_settings():
        sent = mail.send_mail(
            subject=subject,
            message="The project can reach a real SMTP listener.",
            from_email=None,
            recipient_list=[f"transport-probe-{tag}@example.com"],
            fail_silently=False,
        )

    assert sent == 1
    arrived = await_message(f"transport probe {tag}")
    assert "transport probe" in arrived["Subject"]


def test_a_real_signup_delivers_its_verification_mail(client):
    """End to end: the endpoint a user actually hits, through to the mailbox.

    This is the strongest form of the assertion - a route through allauth's
    signup, the project's templates, and a live SMTP connection. A unit test
    that calls the mail helper directly would miss the endpoint wiring, which
    is the part that broke the first time.
    """
    require_smtp()
    tag = uuid.uuid4().hex
    address = f"allauth-probe-{tag}@example.com"

    with smtp_backend_settings():
        response = client.post(
            "/_allauth/browser/v1/auth/signup",
            data={"email": address, "password": "Smoke-Test-Passw0rd!"},
            content_type="application/json",
        )

    # 401 with a pending verification flow, not an error - see test_accounts_flow.
    assert response.status_code == 401, response.content
    arrived = await_message(f"allauth-probe-{tag}")
    assert arrived["Subject"] == (
        "[Campus Market API] Please Confirm Your Email Address"
    )


def test_the_delivered_link_is_the_one_the_spa_can_open(client):
    """The link is checked where the user meets it: in the delivered message.

    ``mail.outbox`` proves the project asked for a frontend URL; only the
    delivered body proves the URL survived the template, the transfer encoding
    and the SMTP hop intact. A link folded across two lines, or percent-encoded
    one step differently than the SPA expects, is a dead end that every
    in-memory assertion in the suite would still pass.
    """
    require_smtp()
    tag = uuid.uuid4().hex
    address = f"link-probe-{tag}@example.com"
    password = "Smoke-Test-Passw0rd!"  # noqa: S105

    with smtp_backend_settings():
        client.post(
            "/_allauth/browser/v1/auth/signup",
            data={"email": address, "password": password},
            content_type="application/json",
        )

    _, body = await_message_text(f"link-probe-{tag}")

    match = re.search(r"https?://\S*?/verify-email\?key=\S+", body)
    assert match, f"no /verify-email link in the delivered message:\n{body}"
    link = match.group(0)
    # The SPA is what the user's browser opens, so the host has to be the SPA.
    assert link.startswith(f"{test_settings.FRONTEND_BASE_URL}/verify-email?key="), link

    # The token is a query parameter, and it is percent-encoded - the browser
    # hands the view the *decoded* value, so the API must accept that one.
    key = urllib.parse.parse_qs(urllib.parse.urlparse(link).query)["key"][0]
    assert key, link

    response = client.post(
        "/_allauth/browser/v1/auth/email/verify",
        data={"key": key},
        content_type="application/json",
    )
    # 401 here means "the request ended anonymous", not "the key was refused";
    # a refused key is 400 with an errors list, which is what this rules out.
    assert response.status_code == 401, response.content
    assert "errors" not in response.json(), response.content

    address_row = EmailAddress.objects.get(email=address)
    assert address_row.verified is True

    # The end of the story the user cares about: the mailed link unlocked login.
    logged_in = client.post(
        "/_allauth/browser/v1/auth/login",
        data={"email": address, "password": password},
        content_type="application/json",
    )
    assert logged_in.status_code == 200, logged_in.content
    assert logged_in.json()["meta"]["is_authenticated"] is True


def test_the_delivered_reset_link_points_at_the_spa(client):
    """The same check for the other token-bearing flow.

    Password reset is the flow where a wrong link is worst: the user is already
    locked out, and a link that lands on the wrong host looks like a broken
    account rather than a broken configuration.
    """
    require_smtp()
    tag = uuid.uuid4().hex
    address = f"reset-probe-{tag}@example.com"
    # S106: not a credential. This account exists for the length of one test in
    # the throwaway test database, is never reachable from outside it, and its
    # password is never used to authenticate - it exists because allauth's reset
    # flow requires one to be set.
    user = User.objects.create_user(
        email=address,
        password="Smoke-Test-Passw0rd!",  # noqa: S106
    )
    EmailAddress.objects.create(
        user=user,
        email=address,
        verified=True,
        primary=True,
    )

    with smtp_backend_settings():
        client.post(
            "/_allauth/browser/v1/auth/password/request",
            data={"email": address},
            content_type="application/json",
        )

    _, body = await_message_text(f"reset-probe-{tag}")

    match = re.search(r"https?://\S*?/reset-password\?key=\S+", body)
    assert match, f"no /reset-password link in the delivered message:\n{body}"
    link = match.group(0)
    assert link.startswith(
        f"{test_settings.FRONTEND_BASE_URL}/reset-password?key=",
    ), link

    key = urllib.parse.parse_qs(urllib.parse.urlparse(link).query)["key"][0]
    new_password = "A-Different-Passphrase-9"  # noqa: S105
    response = client.post(
        "/_allauth/browser/v1/auth/password/reset",
        data={"key": key, "password": new_password},
        content_type="application/json",
    )
    assert response.status_code == 401, response.content
    assert "errors" not in response.json(), response.content

    user.refresh_from_db()
    assert user.check_password(new_password)


def test_the_test_settings_do_not_capture_mail_in_memory():
    """Documents the deliberate split.

    The suite's default backend is ``locmem`` so that hundreds of tests do not
    each open an SMTP connection. This file is the exception, and asserting the
    default here makes the exception explicit rather than accidental.
    """
    assert test_settings.EMAIL_BACKEND.endswith("locmem.EmailBackend")
