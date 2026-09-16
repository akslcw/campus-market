"""Independent acceptance run against the isolated E2E backend.

This is the entry point a reviewer can run to satisfy themselves that the
backend does what the documents say, without reading the test suite and without
trusting it. It drives the **real** stack over HTTP - the same server, the same
database, the same Mailpit the browser E2E uses - and it **asserts** every
claim, so it exits non-zero the moment one of them stops being true.

It is not a replacement for the test suite (which covers far more, and runs
against real services too); it is the short path from "the docs claim X" to
"X was just observed on a running server", which is what an acceptance review
actually needs. Where a claim below is also in `docs/API_IMPLEMENTATION_V1.md`,
that document is the contract and this script is the evidence.

What it walks:

  1. the public surface - ``/api/v1/config/`` and anonymous browsing;
  2. the permission rule - an unverified account is refused on trading with
     ``email_not_verified``, and the same account is not refused once verified;
  3. uploads - a real PNG is accepted, a non-image is refused, and the stored
     file has no public URL;
  4. the listing lifecycle up to ``PENDING``;
  5. the operator chain - password -> TOTP -> Django admin approve -> the
     listing reads back ``APPROVED`` / ``ON_SALE`` and appears in public browse.

Usage (the interpreter and deps come from ``api/``, so run it from there. The
file deliberately carries no shebang and is not executable: there is no system
``requests``/``Pillow`` for one to find, and a script that starts and then dies
on an import is a worse trap than one that never starts):

    cd api
    E2E_RUN_ID=<your run id> \\
    E2E_ADMIN_PASSWORD=<the operator password> \\
    E2E_ADMIN_TOTP_SECRET=<base32 secret> \\
      uv run python ../ops/acceptance_e2e.py

``E2E_ADMIN_PASSWORD`` / ``E2E_ADMIN_TOTP_SECRET`` are read from the environment
and never printed; the two accounts this script creates use the run prefix, so
``./ops/e2e-backend.sh cleanup`` removes them and nothing else. **This script
leaves its data behind on purpose** - so the state it asserted can be inspected
afterwards - and prints the exact cleanup command when it finishes.
"""

from __future__ import annotations

import base64
import hashlib
import hmac
import io
import os
import re
import secrets
import struct
import sys
import time
import urllib.parse
from dataclasses import dataclass, field

import requests
from PIL import Image

BASE = os.environ.get("E2E_BACKEND", "http://127.0.0.1:8001").rstrip("/")
MAILPIT = os.environ.get("E2E_MAILPIT", "http://127.0.0.1:58026").rstrip("/")
RUN = os.environ.get("E2E_RUN_ID", "").strip().lower()
ADMIN_PASSWORD = os.environ.get("E2E_ADMIN_PASSWORD", "")
ADMIN_TOTP_SECRET = os.environ.get("E2E_ADMIN_TOTP_SECRET", "")


def encode_run_id(run_id: str) -> str:
    """The run id as it appears inside an address: ``-`` becomes ``_``.

    Addresses are ``e2e-<run id>-<tag>@...``, so a run id is only an identity if
    its own characters cannot close the prefix early. With hyphens kept as they
    are, run ``a`` builds ``e2e-a-`` and run ``a-b`` builds ``e2e-a-b-`` - whose
    accounts *do* start with ``e2e-a-``, and a cleanup for ``a`` would take
    ``a-b``'s data with it. A run id may not contain ``_`` (see
    ``RUN_ID_PATTERN``), so after encoding the run-id segment holds no hyphen
    and the ``-`` that closes the prefix is the first one after ``e2e-``:
    prefix matching becomes run-id equality.

    Same convention, same reason, as the backend's
    ``users/management/commands/e2e_cleanup.py`` and the browser harness's
    ``tests/e2e/real/run-context.ts``.
    """
    return run_id.replace("-", "_")


RUN_PREFIX = f"e2e-{encode_run_id(RUN)}-" if RUN else "e2e-"
ADMIN_EMAIL = os.environ.get("E2E_ADMIN_EMAIL") or f"{RUN_PREFIX}ops@example.invalid"

# Minted per run, so no password for anything is committed to this repository.
# It is used only against throwaway accounts in the throwaway E2E database, and
# it is never printed.
SELLER_PASSWORD = "acceptance-" + secrets.token_urlsafe(12)


@dataclass
class Report:
    """The running tally, shared by ``check`` and ``finish``.

    A container rather than a module-level rebind: ``check`` needs to mutate it
    from the module scope without a ``global`` statement.
    """

    passed: int = 0
    failures: list[str] = field(default_factory=list)


REPORT = Report()


def check(label: str, ok: bool, detail: object = "") -> bool:
    """Record one claim. Never raises - the walk continues where it can."""
    if ok:
        REPORT.passed += 1
        print(f"  PASS  {label}")
    else:
        REPORT.failures.append(label)
        print(f"  FAIL  {label}\n          observed: {detail}")
    return ok


def fatal(label: str, ok: bool, detail: object = "") -> None:
    """A claim later steps depend on: stop rather than cascade."""
    if not check(label, ok, detail):
        finish(aborted=label)


def finish(aborted: str | None = None) -> None:
    print()
    if aborted:
        print(f"ABORTED at: {aborted}")
    print(f"{REPORT.passed} passed, {len(REPORT.failures)} failed")
    for label in REPORT.failures:
        print(f"  failed: {label}")
    print()
    print("This run's data is still in the E2E database. To remove exactly it:")
    print(f"  E2E_RUN_ID={RUN} ./ops/e2e-backend.sh cleanup --dry-run")
    print(f"  E2E_RUN_ID={RUN} ./ops/e2e-backend.sh cleanup")
    sys.exit(1 if (REPORT.failures or aborted) else 0)


# --------------------------------------------------------------------------
# helpers
# --------------------------------------------------------------------------


def totp(secret: str) -> str:
    """RFC 6238, SHA-1, 6 digits - what allauth's TOTP device expects."""
    counter = int(time.time()) // 30
    digest = hmac.new(
        base64.b32decode(secret.upper(), casefold=True),
        struct.pack(">Q", counter),
        hashlib.sha1,
    ).digest()
    offset = digest[-1] & 0x0F
    value = struct.unpack(">I", digest[offset : offset + 4])[0] & 0x7FFFFFFF
    return f"{value % 10**6:06d}"


def authenticate_totp(
    session: requests.Session,
    secret: str,
    *,
    attempts: int = 2,
) -> requests.Response:
    """Answer the MFA stage, waiting out a spent time step if necessary.

    A TOTP code is single-use *per time step*: allauth stores the last step it
    accepted for the device and refuses that same code again, which is what
    stops a shoulder-surfed code from being replayed inside its 30-second
    window. So a run that authenticates twice in one step - or that follows a
    previous run by less than 30 seconds - gets ``incorrect_code`` for a code
    that is in fact correct. Waiting for the next step is the honest fix; the
    alternative, treating the refusal as a failure, would make this script
    report a security feature as a bug.
    """
    response = session.post(
        f"{BASE}/_allauth/browser/v1/auth/2fa/authenticate",
        json={"code": totp(secret)},
        headers=json_headers(session),
        timeout=15,
    )
    for _ in range(attempts - 1):
        if response.status_code == 200:
            break
        errors = response.json().get("errors") or [{}]
        if errors[0].get("code") != "incorrect_code":
            break
        time.sleep(31 - int(time.time()) % 30)
        response = session.post(
            f"{BASE}/_allauth/browser/v1/auth/2fa/authenticate",
            json={"code": totp(secret)},
            headers=json_headers(session),
            timeout=15,
        )
    return response


def browser() -> requests.Session:
    """A session with allauth's CSRF cookie in place.

    allauth headless is the browser client's API: it authenticates with the
    session cookie and requires the CSRF token on writes, so the cookie has to
    exist before the first POST.
    """
    session = requests.Session()
    session.get(f"{BASE}/_allauth/browser/v1/config", timeout=15)
    return session


def json_headers(session: requests.Session) -> dict:
    return {
        "Content-Type": "application/json",
        "X-CSRFToken": session.cookies["csrftoken"],
        "Referer": f"{BASE}/",
    }


def form_headers(session: requests.Session, referer: str | None = None) -> dict:
    return {
        "X-CSRFToken": session.cookies["csrftoken"],
        "Referer": referer or f"{BASE}/",
    }


def verification_key(address: str) -> str | None:
    """The ``key`` out of the newest verification mail Mailpit captured.

    Matched on the recipient, so two accounts in one run cannot pick up each
    other's link. Percent-decoded because the SPA's router decodes it before the
    client posts it back.
    """
    listing = requests.get(f"{MAILPIT}/api/v1/messages", timeout=15).json()
    for summary in listing.get("messages", []):
        to = [t["Address"].lower() for t in summary.get("To", [])]
        if address.lower() not in to:
            continue
        message = requests.get(
            f"{MAILPIT}/api/v1/message/{summary['ID']}",
            timeout=15,
        ).json()
        match = re.search(r"key=([A-Za-z0-9%._-]+)", message.get("Text", ""))
        if match:
            return urllib.parse.unquote(match.group(1))
    return None


def png(width: int = 64, height: int = 48) -> bytes:
    buffer = io.BytesIO()
    Image.new("RGB", (width, height), (200, 30, 90)).save(buffer, format="PNG")
    return buffer.getvalue()


def signup(session: requests.Session, email: str, password: str) -> int:
    return session.post(
        f"{BASE}/_allauth/browser/v1/auth/signup",
        json={"email": email, "password": password},
        headers=json_headers(session),
        timeout=15,
    ).status_code


def login(session: requests.Session, email: str, password: str) -> requests.Response:
    return session.post(
        f"{BASE}/_allauth/browser/v1/auth/login",
        json={"email": email, "password": password},
        headers=json_headers(session),
        timeout=15,
    )


def code_of(response: requests.Response) -> object:
    try:
        return response.json().get("code")
    except ValueError:
        return response.text[:200]


def find_email_address_pk(operator: requests.Session, needle: str) -> str | None:
    """The admin's changelist id for the one address matching ``needle``.

    Searched with a short substring rather than the whole address: the admin
    tokenises the query, and a full address with its punctuation matches
    nothing. Exactly one row must come back - if the run prefix matched two, the
    caller would be about to edit somebody else's address.
    """
    page = operator.get(
        f"{BASE}/admin/account/emailaddress/",
        params={"q": needle},
        timeout=15,
    )
    if page.status_code != 200:
        return None
    pks = sorted(
        set(re.findall(r"/admin/account/emailaddress/(\d+)/change/", page.text))
    )
    return pks[0] if len(pks) == 1 else None


def set_verified(operator: requests.Session, pk: str, *, verified: bool) -> bool:
    """Tick or untick ``verified`` on an address, through the admin's own form.

    The form is replayed from what the admin rendered, so a field this script
    does not know about is carried through unchanged instead of being silently
    blanked. ``verified`` is the exception: it is set from the argument.
    """
    url = f"{BASE}/admin/account/emailaddress/{pk}/change/"
    page = operator.get(url, timeout=15)
    if page.status_code != 200:
        return False

    fields: dict[str, str] = {}
    for tag in re.findall(r"<input\b[^>]*>", page.text):
        name = re.search(r'\bname="([^"]+)"', tag)
        if not name:
            continue
        value = re.search(r'\bvalue="([^"]*)"', tag)
        fields[name.group(1)] = value.group(1) if value else ""
    if "email" not in fields:
        return False

    for submit in ("_save", "_addanother", "_continue", "_popup"):
        fields.pop(submit, None)
    fields.pop("verified", None)
    if verified:
        fields["verified"] = "on"
    fields["csrfmiddlewaretoken"] = operator.cookies["csrftoken"]
    return operator.post(
        url,
        data=fields,
        headers=form_headers(operator, referer=url),
        timeout=15,
    ).status_code in (200, 302)


# --------------------------------------------------------------------------
# the walk
# --------------------------------------------------------------------------


def section(title: str) -> None:
    print(f"\n== {title} ==")


def section_0_stack() -> None:
    """Refuse to assert anything about a stack that is not actually up."""
    section("0. the stack is up and isolated")
    ready = requests.get(f"{BASE}/health/ready/", timeout=15)
    fatal(
        "health/ready is ok",
        ready.status_code == 200 and ready.json().get("status") == "ok",
        ready.text[:200],
    )
    fatal(
        "Mailpit is reachable on the E2E port",
        requests.get(f"{MAILPIT}/api/v1/messages", timeout=15).status_code == 200,
    )


def section_1_public_surface() -> None:
    """What anybody on the internet can see, with no account at all."""
    section("1. public surface (no session)")
    config = requests.get(f"{BASE}/api/v1/config/", timeout=15)
    fatal("GET /api/v1/config/ is 200", config.status_code == 200, config.status_code)
    body = config.json()
    expected_keys = {
        "site_name",
        "campus_name",
        "contact",
        "terms",
        "privacy",
        "trade_rules",
        "max_images_per_listing",
    }
    check(
        "config carries exactly the documented keys",
        set(body) == expected_keys,
        sorted(body),
    )
    check(
        "config publishes the per-listing image limit",
        isinstance(body.get("max_images_per_listing"), int)
        and body["max_images_per_listing"] >= 1,
        body.get("max_images_per_listing"),
    )
    text_keys = expected_keys - {"max_images_per_listing"}
    check(
        "unconfigured text is the empty string, not a placeholder",
        all(isinstance(body.get(k), str) for k in text_keys),
        {k: body.get(k) for k in ("site_name", "campus_name", "contact")},
    )
    check(
        "config does not leak deployment internals",
        not any(
            marker in str(body).lower()
            for marker in ("password", "secret", "postgres://", "redis://")
        ),
    )

    browse = requests.get(f"{BASE}/api/v1/listings/", timeout=15)
    check("anonymous browsing is 200", browse.status_code == 200, browse.status_code)

    schema = requests.get(f"{BASE}/api/schema/", timeout=15)
    check("the schema is not public", schema.status_code == 403, schema.status_code)


def section_2_unconfirmed_account() -> None:
    """An account that has not confirmed its address is not a trader."""
    section("2. an unconfirmed account cannot trade")
    anonymous = requests.post(
        f"{BASE}/api/v1/listings/",
        json={
            "title": "Should not exist",
            "description": "Posted with no session.",
            "price_cents": 100,
            "category": 1,
            "condition": "GOOD",
        },
        headers={"Content-Type": "application/json"},
        timeout=15,
    )
    check(
        "an anonymous caller is refused on publish",
        anonymous.status_code in (401, 403),
        anonymous.status_code,
    )

    # ``ACCOUNT_EMAIL_VERIFICATION = "mandatory"`` means an account that has not
    # confirmed its address never gets a session in the first place, so the
    # refusal here is "you are not signed in" rather than "your address is
    # unconfirmed". That is the stronger of the two outcomes, and asserting it
    # is what keeps a settings change from quietly weakening the front door.
    # The ``email_not_verified`` branch itself needs a session that outlives a
    # loss of verification - section 7 produces exactly that.
    unconfirmed = browser()
    unconfirmed_email = f"{RUN_PREFIX}unconfirmed@example.invalid"
    fatal(
        "signup succeeds for the unconfirmed account",
        signup(unconfirmed, unconfirmed_email, SELLER_PASSWORD) in (200, 401),
    )
    session_view = unconfirmed.get(f"{BASE}/api/v1/session/", timeout=15)
    check(
        "signup did NOT hand out a session (verification is mandatory)",
        session_view.status_code == 200 and session_view.json().get("user") is None,
        session_view.text[:200],
    )
    refused = unconfirmed.post(
        f"{BASE}/api/v1/listings/",
        json={
            "title": "Should not exist",
            "description": "Posted by an unconfirmed account.",
            "price_cents": 100,
            "category": 1,
            "condition": "GOOD",
        },
        headers=json_headers(unconfirmed),
        timeout=15,
    )
    check(
        "and it cannot publish",
        refused.status_code in (401, 403),
        f"{refused.status_code} {code_of(refused)}",
    )


def section_3_verified_seller() -> requests.Session:
    """Sign up, confirm the address through Mailpit, and log in.

    Returns the seller's session, which every later section trades with.
    """
    section("3. a verified seller")
    seller = browser()
    seller_email = f"{RUN_PREFIX}seller@example.invalid"
    fatal(
        "signup succeeds for the seller",
        signup(seller, seller_email, SELLER_PASSWORD) in (200, 401),
    )
    # A run id is meant to be spent once. If this one already has a verified
    # seller - a previous attempt reached this far - the address cannot be
    # confirmed a second time, and allauth answers the stale key with
    # ``invalid_or_expired_key``. That is the server being right, so it is
    # reported as a used-up run id rather than as a defect.
    if login(seller, seller_email, SELLER_PASSWORD).status_code == 200:
        print(
            f"\n  The run id {RUN} already has a verified seller, so this walk "
            "cannot\n  re-verify it. Clear the run first, or use a fresh "
            "E2E_RUN_ID:\n"
            f"    E2E_RUN_ID={RUN} ./ops/e2e-backend.sh cleanup\n"
        )
        finish(aborted="run id already used")

    key = verification_key(seller_email)
    fatal("the verification mail arrived in Mailpit", key is not None, seller_email)
    verified = seller.post(
        f"{BASE}/_allauth/browser/v1/auth/email/verify",
        json={"key": key},
        headers=json_headers(seller),
        timeout=15,
    )
    # Confirming an address does not sign the account in (``ACCOUNT_LOGIN_ON_
    # EMAIL_CONFIRMATION`` is off), and allauth answers an unauthenticated
    # caller with 401 "not signed in" - which is the same status it uses for a
    # wrong key. So the status alone proves nothing here; that the *fact* landed
    # is asserted by the two checks below, which are what actually matter.
    check(
        "the verification key is accepted",
        verified.status_code in (200, 401),
        verified.text[:200],
    )

    logged_in = login(seller, seller_email, SELLER_PASSWORD)
    check("the seller can log in", logged_in.status_code == 200, logged_in.text[:200])
    session_body = seller.get(f"{BASE}/api/v1/session/", timeout=15).json()
    seller_user = session_body.get("user") or {}
    check(
        "the session reports the account as verified and ACTIVE",
        seller_user.get("email_verified") is True
        and seller_user.get("state") == "ACTIVE",
        seller_user,
    )
    return seller


def section_4_uploads(seller: requests.Session) -> str:
    """A real image is accepted, junk is not, and the bytes stay private.

    Returns the upload id, which section 5 attaches to the listing.
    """
    section("4. uploads")
    good = seller.post(
        f"{BASE}/api/v1/uploads/",
        files={"file": ("shot.png", png(), "image/png")},
        data={"kind": "LISTING"},
        headers=form_headers(seller),
        timeout=30,
    )
    fatal(
        "a real PNG is accepted (201)",
        good.status_code == 201,
        f"{good.status_code} {good.text[:200]}",
    )
    upload_id = good.json()["id"]

    junk = seller.post(
        f"{BASE}/api/v1/uploads/",
        files={"file": ("payload.png", b"not an image at all", "image/png")},
        data={"kind": "LISTING"},
        headers=form_headers(seller),
        timeout=30,
    )
    check(
        "a non-image with an image name is refused (corrupt_image)",
        junk.status_code in (400, 415) and code_of(junk) == "corrupt_image",
        f"{junk.status_code} {code_of(junk)}",
    )

    bad_kind = seller.post(
        f"{BASE}/api/v1/uploads/",
        files={"file": ("shot.png", png(), "image/png")},
        data={"kind": "AVATAR"},
        headers=form_headers(seller),
        timeout=30,
    )
    check(
        "an unknown upload kind is refused",
        bad_kind.status_code == 400,
        f"{bad_kind.status_code} {bad_kind.text[:120]}",
    )

    content = seller.get(f"{BASE}/api/v1/uploads/{upload_id}/content/", timeout=15)
    check(
        "the stored bytes are readable through the authenticated endpoint",
        content.status_code == 200 and content.content.startswith(b"\x89PNG"),
        f"{content.status_code} {content.headers.get('Content-Type')}",
    )
    anonymous_content = requests.get(
        f"{BASE}/api/v1/uploads/{upload_id}/content/",
        timeout=15,
    )
    check(
        "the same bytes are not readable without a session",
        anonymous_content.status_code in (403, 404),
        anonymous_content.status_code,
    )
    return upload_id


def section_5_lifecycle(seller: requests.Session, upload_id: str) -> tuple[str, int]:
    """Draft -> submit -> ``PENDING``, and invisible in the public browse.

    Returns the listing id and the category it used, so section 6 can approve
    it and section 7 can publish again with the same shape.
    """
    section("5. the listing lifecycle")
    categories = requests.get(f"{BASE}/api/v1/categories/", timeout=15).json()
    fatal("categories are published", len(categories) >= 1, len(categories))
    category = categories[0]["id"]

    created = seller.post(
        f"{BASE}/api/v1/listings/",
        json={
            "title": f"Acceptance {RUN}",
            "description": "Created by ops/acceptance_e2e.py.",
            "price_cents": 1234,
            "category": category,
            "condition": "GOOD",
            "images": [upload_id],
        },
        headers=json_headers(seller),
        timeout=15,
    )
    fatal(
        "a verified seller can create a listing (201)",
        created.status_code == 201,
        f"{created.status_code} {created.text[:300]}",
    )
    listing = created.json()
    listing_id = listing["id"]
    check(
        "a new listing starts as a DRAFT, not visible to anybody",
        listing.get("moderation_status") == "DRAFT",
        listing.get("moderation_status"),
    )

    submitted = seller.post(
        f"{BASE}/api/v1/listings/{listing_id}/submit/",
        headers=form_headers(seller),
        timeout=15,
    )
    check(
        "submitting moves it to PENDING",
        submitted.status_code == 200
        and submitted.json().get("moderation_status") == "PENDING",
        f"{submitted.status_code} {submitted.text[:200]}",
    )

    hidden = requests.get(
        f"{BASE}/api/v1/listings/",
        params={"q": f"Acceptance {RUN}"},
        timeout=15,
    )
    check(
        "a PENDING listing is not in the public browse",
        hidden.status_code == 200 and hidden.json().get("count") == 0,
        hidden.text[:200],
    )
    return listing_id, category


def section_6_operator_approves(listing_id: str) -> requests.Session:
    """Password, then TOTP, then the admin action that publishes the listing.

    Returns the operator's session, which section 7 needs for the admin.
    """
    section("6. the operator chain: password -> TOTP -> admin approve")
    operator = browser()
    password_step = login(operator, ADMIN_EMAIL, ADMIN_PASSWORD)
    flows = {f["id"]: f for f in password_step.json().get("data", {}).get("flows", [])}
    fatal(
        "the password step alone does NOT sign the operator in (401 + mfa pending)",
        password_step.status_code == 401
        and flows.get("mfa_authenticate", {}).get("is_pending") is True,
        f"{password_step.status_code} flows={sorted(flows)}",
    )

    mfa = authenticate_totp(operator, ADMIN_TOTP_SECRET)
    fatal("the TOTP code completes the sign-in", mfa.status_code == 200, mfa.text[:200])

    changelist = operator.get(f"{BASE}/admin/listings/listing/", timeout=15)
    check(
        "the operator reaches the admin changelist",
        changelist.status_code == 200,
        changelist.status_code,
    )

    review_url = f"{BASE}/admin/listings/listing/{listing_id}/approve/"
    page = operator.get(review_url, timeout=15)
    fatal("the approve action renders", page.status_code == 200, page.status_code)
    applied = operator.post(
        review_url,
        data={"csrfmiddlewaretoken": operator.cookies["csrftoken"], "_confirm": "yes"},
        headers=form_headers(operator, referer=review_url),
        timeout=15,
    )
    # Deliberately NOT matched on the admin's confirmation wording: that text
    # belongs to Unfold and to the translation catalogue, and it is not part of
    # any contract. Whether the action applied is asserted where it is
    # observable - on the listing, in the next two checks.
    check(
        "the approve action completes",
        applied.status_code in (200, 302),
        f"{applied.status_code}",
    )

    after = requests.get(f"{BASE}/api/v1/listings/{listing_id}/", timeout=15)
    after_body = after.json() if after.status_code == 200 else {}
    check(
        "the listing now reads APPROVED / ON_SALE",
        after_body.get("moderation_status") == "APPROVED"
        and after_body.get("sale_status") == "ON_SALE",
        f"{after_body.get('moderation_status')} / {after_body.get('sale_status')}",
    )
    visible = requests.get(
        f"{BASE}/api/v1/listings/",
        params={"q": f"Acceptance {RUN}"},
        timeout=15,
    )
    check(
        "and it is now in the public browse",
        visible.status_code == 200 and visible.json().get("count", 0) >= 1,
        visible.text[:200],
    )
    return operator


def section_7_losing_verification(
    operator: requests.Session,
    seller: requests.Session,
    category: int,
) -> None:
    """Eligibility is re-checked on every write, not once at login.

    With verification mandatory (``ACCOUNT_EMAIL_VERIFICATION = "mandatory"``)
    an unconfirmed account never gets a session in the first place, so the only
    way to observe the ``email_not_verified`` branch is an operator withdrawing
    verification from an account that already holds one. That is a real operator
    action, taken here through the admin over HTTP, not a test-only back door -
    which is why this is the last section: the seller has to have traded
    successfully first, or there would be nothing to withdraw.
    """
    section("7. losing verification stops an existing session from trading")
    # The rule this walks is the one that matters most: eligibility is checked on
    # every write, not once at login. With verification mandatory, the only way
    # to observe it is an operator withdrawing verification from an account that
    # already holds a session - which is a real operator action, done here
    # through the admin over HTTP, not through a test-only back door.
    # Located by the run prefix, not by the raw run id: in the encoded address
    # the run-id segment has underscores (see encode_run_id above).
    pk = find_email_address_pk(operator, f"{RUN_PREFIX}seller")
    check("the operator can find the seller's address in the admin", pk is not None, pk)
    if pk is not None:
        check(
            "the operator can withdraw verification",
            set_verified(operator, pk, verified=False),
        )
        still_signed_in = seller.get(f"{BASE}/api/v1/session/", timeout=15)
        current_user = still_signed_in.json().get("user") or {}
        check(
            "the seller's session survives the change (this is the point)",
            still_signed_in.status_code == 200
            and current_user.get("email_verified") is False,
            still_signed_in.text[:200],
        )
        denied = seller.post(
            f"{BASE}/api/v1/listings/",
            json={
                "title": "Should not exist either",
                "description": "Posted after verification was withdrawn.",
                "price_cents": 100,
                "category": category,
                "condition": "GOOD",
            },
            headers=json_headers(seller),
            timeout=15,
        )
        check(
            "and publishing is now refused with email_not_verified",
            denied.status_code == 403 and code_of(denied) == "email_not_verified",
            f"{denied.status_code} {code_of(denied)}",
        )
        check(
            "the refusal carries a message a client can show",
            (denied.json().get("detail") or "").strip() != "",
            denied.text[:200],
        )
        check(
            "the operator can put it back",
            set_verified(operator, pk, verified=True),
        )
        restored = seller.post(
            f"{BASE}/api/v1/listings/",
            json={
                "title": f"Acceptance {RUN} (after re-verification)",
                "description": "Republished once verification was restored.",
                "price_cents": 999,
                "category": category,
                "condition": "GOOD",
            },
            headers=json_headers(seller),
            timeout=15,
        )
        check(
            "and the same request succeeds once verification is restored",
            restored.status_code == 201,
            f"{restored.status_code} {restored.text[:200]}",
        )


def main() -> None:
    """Run the walk in order, handing each section what the next one needs."""
    if not RUN:
        sys.exit("E2E_RUN_ID is required (accounts are created with its prefix)")
    if not (ADMIN_PASSWORD and ADMIN_TOTP_SECRET):
        sys.exit(
            "E2E_ADMIN_PASSWORD and E2E_ADMIN_TOTP_SECRET are required for the "
            "operator chain; provision the account with `./ops/e2e-backend.sh admin`"
        )

    print(f"backend {BASE}   mailpit {MAILPIT}   run {RUN}")

    section_0_stack()
    section_1_public_surface()
    section_2_unconfirmed_account()
    seller = section_3_verified_seller()
    upload_id = section_4_uploads(seller)
    listing_id, category = section_5_lifecycle(seller, upload_id)
    operator = section_6_operator_approves(listing_id)
    section_7_losing_verification(operator, seller, category)

    finish()


if __name__ == "__main__":
    main()
