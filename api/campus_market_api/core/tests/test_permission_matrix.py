"""The trading-eligibility matrix, evaluated per identity.

Why one file instead of a case in each app's tests
--------------------------------------------------
"Who may do this" is one decision made in two places - ``core.permissions``
and the ``get_permissions`` of each viewset - and the halves can drift apart: a
permission class can be right while a viewset quietly hands a looser set to one
action. Reading either half alone does not show that. So the matrix below
drives **every implemented entry point** with **every identity** and asserts
the pair ``(status, code)`` the client actually receives.

The identities are the axes the domain distinguishes (DOMAIN_DESIGN 权限矩阵):

=====================  ==============================================
anonymous              no session at all
verified user          the ordinary trader: confirmed address, ACTIVE
unverified user        signed in, address not confirmed
banned (verified)      the ban is the only failing gate
banned (unverified)    both gates closed - pins which one reports
operator (verified)    staff, address confirmed
operator (unverified)  staff, address **not** confirmed
=====================  ==============================================

The last row is the regression this file was written for: ``IsVerified`` used
to return True for any ``is_staff`` account, so an operator whose address had
never been confirmed could publish, upload and edit while an ordinary account
in the same state was refused. Trading eligibility follows from the address an
account confirmed. Operators are not barred from trading by this - the row
above it is allowed - they simply get no shortcut around confirming one.

The admin surface is a *different* path and is checked separately, in
``core/tests/test_staff_mfa_enrollment.py``.
"""

from __future__ import annotations

import types
from typing import TYPE_CHECKING

import pytest
from django.test import Client

from campus_market_api.core.permissions import IsVerified
from campus_market_api.core.permissions import IsVerifiedActiveUser
from campus_market_api.listings.tests.factories import make_category
from campus_market_api.listings.tests.factories import make_on_sale_listing
from campus_market_api.uploads.models import UploadKind
from campus_market_api.uploads.tests import images
from campus_market_api.uploads.tests.factories import make_upload
from campus_market_api.users.tests.factories import BannedUserFactory
from campus_market_api.users.tests.factories import StaffUserFactory
from campus_market_api.users.tests.factories import UserFactory

if TYPE_CHECKING:
    # The identity table below is annotated with ``User | None``; every user it
    # actually builds comes from the factories.
    from campus_market_api.users.models import User

pytestmark = pytest.mark.django_db

LISTINGS_URL = "/api/v1/listings/"
UPLOADS_URL = "/api/v1/uploads/"
PROFILE_URL = "/api/v1/profile/"

# The refusal the framework produces for an anonymous caller. DRF raises
# ``NotAuthenticated`` (401) from ``permission_denied``, then downgrades it to
# 403 in ``handle_exception`` because SessionAuthentication sends no
# ``WWW-Authenticate`` header; the *code* is still ``not_authenticated``, which
# is what a client switches on.
ANONYMOUS = (403, "not_authenticated")
REFUSED_UNVERIFIED = (403, "email_not_verified")
REFUSED_INACTIVE = (403, "account_not_active")

# What a verified, active caller gets from a "verified active user" endpoint.
SUCCESS = (201, None)

# identity -> (status, code) from an endpoint that requires a verified, active
# account.
VERIFIED_ACTIVE_MATRIX: dict[str, tuple[int, str | None]] = {
    "anonymous": ANONYMOUS,
    "verified_user": SUCCESS,
    "unverified_user": REFUSED_UNVERIFIED,
    "banned_verified": REFUSED_INACTIVE,
    # Both gates closed: the verification leg is checked first, so that is the
    # message the client shows. Pinned because the client picks its copy from
    # the code, and "confirm your address" is the actionable one.
    "banned_unverified": REFUSED_UNVERIFIED,
    "operator_verified": SUCCESS,
    # The regression. Before the fix this row was SUCCESS.
    "operator_unverified": REFUSED_UNVERIFIED,
}


@pytest.fixture
def identities(db) -> dict[str, User | None]:
    """One account per identity.

    Function scoped, so each test starts from rows it made and the database is
    rolled back between them - an identity that mutated one of these accounts
    cannot reach the next test.
    """
    return {
        "anonymous": None,
        "verified_user": UserFactory(verified=True),
        "unverified_user": UserFactory(),
        "banned_verified": BannedUserFactory(verified=True),
        "banned_unverified": BannedUserFactory(),
        "operator_verified": StaffUserFactory(verified=True),
        "operator_unverified": StaffUserFactory(verified=False),
    }


@pytest.fixture
def client_for(identities):
    def build(name: str) -> Client:
        client = Client()
        user = identities[name]
        if user is not None:
            client.force_login(user)
        return client

    return build


def _referenced_names(function) -> set[str]:
    """Every attribute name and string constant the function can touch.

    Walks nested code objects too, so a role check hidden inside a comprehension
    or a lambda is caught rather than missed.
    """
    names: set[str] = set()
    pending = [function.__code__]
    while pending:
        code = pending.pop()
        names |= set(code.co_names)
        for constant in code.co_consts:
            if isinstance(constant, str):
                names.add(constant)
            elif isinstance(constant, types.CodeType):
                pending.append(constant)
    return names


# --------------------------------------------------------------------------- #
# the entry points that require a verified, active account
# --------------------------------------------------------------------------- #


def _post_listing(client: Client):
    return client.post(
        LISTINGS_URL,
        data={
            "title": "A used textbook",
            "description": "Barely read.",
            "price_cents": 2500,
            "category": make_category().pk,
            "condition": "GOOD",
        },
        content_type="application/json",
    )


def _post_upload(client: Client):
    """A real PNG through the real multipart endpoint.

    Not a stub file: ``create_upload`` decodes the bytes it is handed, so a
    placeholder would be refused for a reason unrelated to permissions.
    """
    return client.post(
        UPLOADS_URL,
        data={
            "file": images.upload_file(images.png_bytes()),
            "kind": UploadKind.LISTING,
        },
        format="multipart",
    )


class TestPublishingAListing:
    @pytest.mark.parametrize("identity", sorted(VERIFIED_ACTIVE_MATRIX))
    def test_the_matrix(self, client_for, identity):
        expected_status, expected_code = VERIFIED_ACTIVE_MATRIX[identity]

        response = _post_listing(client_for(identity))

        assert response.status_code == expected_status, response.content
        if expected_code is not None:
            assert response.json()["code"] == expected_code, response.content


class TestUploadingAPrivateAttachment:
    """The same gate, on the endpoint that accepts user files.

    Checked separately rather than assumed: this viewset builds its permission
    list on its own, so it can be fixed while the other one keeps the old rule.
    """

    @pytest.mark.parametrize("identity", sorted(VERIFIED_ACTIVE_MATRIX))
    def test_the_matrix(self, client_for, identity):
        expected_status, expected_code = VERIFIED_ACTIVE_MATRIX[identity]

        response = _post_upload(client_for(identity))

        assert response.status_code == expected_status, response.content
        if expected_code is not None:
            assert response.json()["code"] == expected_code, response.content


# --------------------------------------------------------------------------- #
# entry points that are deliberately looser
# --------------------------------------------------------------------------- #


class TestEditingAnOwnListing:
    """Ownership and eligibility are separate rules.

    A matrix that varied only the account axes would not notice if ownership
    stopped being checked, so the stranger row is here on purpose.
    """

    def test_a_verified_stranger_cannot_edit_someone_elses_listing(
        self,
        identities,
    ):
        listing = make_on_sale_listing(identities["verified_user"])
        client = Client()
        client.force_login(UserFactory(verified=True))

        response = client.patch(
            f"{LISTINGS_URL}{listing.pk}/",
            data={"title": "Taken over"},
            content_type="application/json",
        )

        # 400 ``listing_not_owned``, not 404: the listing is on sale, so it is
        # visible to this caller and hiding its existence is not the goal. The
        # refusal is the domain's - the caller may see it, not edit it.
        assert response.status_code == 400, response.content
        assert response.json()["code"] == "listing_not_owned"
        listing.refresh_from_db()
        assert listing.title != "Taken over"

    def test_an_unverified_operator_cannot_edit_its_own_listing(
        self,
        client_for,
        identities,
    ):
        """Ownership does not rescue eligibility."""
        listing = make_on_sale_listing(identities["operator_unverified"])

        response = client_for("operator_unverified").patch(
            f"{LISTINGS_URL}{listing.pk}/",
            data={"title": "Edited anyway"},
            content_type="application/json",
        )

        assert response.status_code == 403, response.content
        assert response.json()["code"] == "email_not_verified"


class TestFavouritingIsDeliberatelyLooser:
    """Favouriting is private and reversible, so it does not need verification.

    权限矩阵脚注 10. A *banned* account still may not: being allowed to act at
    all is a different question from having confirmed an address.

    The success status is 204 - the action toggles, so there is no entity to
    return and the second POST is a no-op.
    """

    def _favourite(self, client: Client, listing_id):
        return client.post(f"{LISTINGS_URL}{listing_id}/favorite/")

    def test_an_unverified_user_may_favourite(self, client_for, identities):
        listing = make_on_sale_listing(identities["verified_user"])

        response = self._favourite(client_for("unverified_user"), listing.pk)

        assert response.status_code == 204, response.content

    def test_an_unverified_operator_may_favourite_too(self, client_for, identities):
        """The looser rule is looser for everyone - it is not per-role."""
        listing = make_on_sale_listing(identities["verified_user"])

        response = self._favourite(client_for("operator_unverified"), listing.pk)

        assert response.status_code == 204, response.content

    def test_a_banned_user_may_not(self, client_for, identities):
        listing = make_on_sale_listing(identities["verified_user"])

        response = self._favourite(client_for("banned_unverified"), listing.pk)

        assert response.status_code == 403, response.content
        assert response.json()["code"] == "account_not_active"

    def test_an_anonymous_caller_may_not(self, client_for, identities):
        listing = make_on_sale_listing(identities["verified_user"])

        response = self._favourite(client_for("anonymous"), listing.pk)

        assert response.status_code == ANONYMOUS[0]


class TestReadingOnesOwnProfile:
    """``GET /profile/`` needs only a session: it reads your own record.

    Included because it is the authenticated endpoint with no verification leg,
    so it is where a change to ``IsVerified`` would show up as an accidental
    tightening.
    """

    @pytest.mark.parametrize(
        ("identity", "expected_status"),
        [
            ("anonymous", ANONYMOUS[0]),
            ("verified_user", 200),
            ("unverified_user", 200),
            ("banned_unverified", 200),
            ("operator_unverified", 200),
        ],
    )
    def test_the_matrix(self, client_for, identity, expected_status):
        assert client_for(identity).get(PROFILE_URL).status_code == expected_status


class TestThePrivateAttachmentRead:
    """Reading an upload's bytes is decided by policy, not by this matrix.

    A stranger gets 404 - the same answer as for an id that does not exist - so
    the endpoint is not an existence oracle.
    """

    def test_the_owner_reads_its_own_file(self, client_for, identities):
        upload = make_upload(identities["verified_user"])

        response = client_for("verified_user").get(
            f"{UPLOADS_URL}{upload.pk}/content/",
        )

        assert response.status_code == 200

    @pytest.mark.parametrize(
        "identity",
        ["anonymous", "unverified_user", "banned_verified"],
    )
    def test_a_stranger_gets_the_same_404(self, client_for, identities, identity):
        upload = make_upload(identities["verified_user"])

        response = client_for(identity).get(f"{UPLOADS_URL}{upload.pk}/content/")

        assert response.status_code == 404, response.content

    @pytest.mark.parametrize(
        "identity",
        ["operator_verified", "operator_unverified"],
    )
    def test_an_operator_reads_any_file_and_that_is_deliberate(
        self,
        client_for,
        identities,
        identity,
    ):
        """The moderation read is a role capability, not a trading one.

        ``uploads.policies.can_read_upload`` grants staff a blanket read so an
        operator can audit evidence (裁决 7). It is therefore *not* narrowed by
        the trading gate, and this row records that on purpose rather than
        leaving it to be discovered.

        Two things keep it from being a way around the fix:

        * it is unreachable through a normal login - ``ACCOUNT_EMAIL_VERIFICATION``
          is ``mandatory``, so an address that is not confirmed cannot get a
          session at all (asserted in ``test_staff_mfa_enrollment``); and
        * reading is the audit direction. Nothing here lets an operator trade,
          publish or edit on an unverified address.

        Known gap, recorded in ``docs/BACKEND_STAGE12_REPORT.md``: access is
        scoped by *role*, not by the ticket the operator is working on. Narrowing
        it is part of the audit/ticket feature (DOMAIN_DESIGN 14.5), not of this
        batch.
        """
        upload = make_upload(identities["verified_user"])

        response = client_for(identity).get(f"{UPLOADS_URL}{upload.pk}/content/")

        assert response.status_code == 200, response.content


# --------------------------------------------------------------------------- #
# the guard on the guard
# --------------------------------------------------------------------------- #


class TestNoRoleShortcutSurvivesInThePermissionClasses:
    """Look for a role check in the permission classes' *compiled* bodies.

    A behavioural test only covers the routes it knows about; this asserts the
    property the fix is about - that these classes decide from the account,
    never from ``is_staff`` - so a shortcut added for a *new* endpoint fails
    here instead of going unnoticed.

    Deliberately not ``inspect.getsource``: the source includes the docstrings,
    and these classes now *mention* ``is_staff`` to explain why they ignore it.
    Bytecode names and constants are what actually runs, so that is what is
    read - and a `getattr(user, "is_staff")` would be caught too, because the
    attribute name then appears as a string constant.
    """

    @pytest.mark.parametrize("permission", [IsVerified, IsVerifiedActiveUser])
    def test_the_class_does_not_read_is_staff(self, permission):
        referenced = _referenced_names(permission.has_permission)

        assert "is_staff" not in referenced, (
            f"{permission.__name__}.has_permission consults is_staff; trading "
            "eligibility must follow the account's verified address."
        )

    def test_the_composed_permission_reports_the_failing_legs_code(
        self,
        rf,
        identities,
    ):
        """The specific code survives composition.

        Without this the matrix above would still pass on the status while the
        client lost the ability to tell "confirm your address" from "your
        account is suspended" - both are 403s.
        """
        request = rf.get("/")
        request.user = identities["banned_unverified"]

        assert IsVerifiedActiveUser().has_permission(request, None) is False
        # A fresh instance: ``has_permission`` records the answer on ``self``.
        permission = IsVerifiedActiveUser()
        assert permission.has_permission(request, None) is False
        assert permission.code == IsVerified.code

        request.user = identities["verified_user"]
        assert IsVerifiedActiveUser().has_permission(request, None) is True
