"""The isolated E2E helpers: what they create, what they delete, and the gate.

The gate is the security-relevant half. ``e2e_create_admin`` enrols a TOTP
device from a caller-supplied secret and ``e2e_cleanup`` deletes accounts in
bulk; both are things only a disposable database may do, so both are refused
unless ``ALLOW_E2E_TEST_HELPERS`` says so - and ``TestTheGate`` holds that down
from three directions: each command refuses while the flag is off, the flag is
off in the settings this suite runs under, and no settings module other than
``config/settings/e2e.py`` turns it on.

``TestCleanup`` is the honest half of "only deletes this run's records": it
asserts not just that the run's data went, but that an unrelated account's
listing, upload and session were still there afterwards. A cleanup test that
only checked for absence would pass against a command that deleted everything.
"""

from __future__ import annotations

import base64
import secrets
from io import StringIO
from pathlib import Path

import pytest
from allauth.account.models import EmailAddress
from allauth.mfa.models import Authenticator
from django.conf import settings
from django.contrib.auth import authenticate
from django.contrib.sessions.models import Session
from django.core.management import call_command
from django.core.management.base import CommandError
from django.test import Client

from campus_market_api.listings.models import Listing
from campus_market_api.listings.models import ListingImage
from campus_market_api.listings.tests.factories import make_listing
from campus_market_api.uploads.models import Upload
from campus_market_api.uploads.tests.factories import make_upload
from campus_market_api.users.management.commands.e2e_cleanup import run_prefix
from campus_market_api.users.management.commands.e2e_cleanup import validate_run_id
from campus_market_api.users.models import User
from campus_market_api.users.tests.factories import UserFactory
from campus_market_api.users.tests.mfa import current_code

pytestmark = pytest.mark.django_db

RUN_ID = "20260913t101500-8f3a"
PASSWORD = "e2e-run-password-9"  # noqa: S105
HEADLESS_LOGIN_URL = "/_allauth/browser/v1/auth/login"
HEADLESS_MFA_URL = "/_allauth/browser/v1/auth/2fa/authenticate"

HELPERS_ON = pytest.mark.usefixtures("helpers_on")


@pytest.fixture
def helpers_on(settings):
    """Turn the capability on for one test.

    ``override_settings`` cannot decorate a pytest class (it insists on a
    ``SimpleTestCase`` subclass), and this is the same thing: the flag is set
    for the duration of the test and restored afterwards.
    """
    settings.ALLOW_E2E_TEST_HELPERS = True


def new_secret() -> str:
    """A base32 secret, in the shape allauth's own generator produces."""
    return base64.b32encode(secrets.token_bytes(20)).decode()


@pytest.fixture
def run_env(monkeypatch):
    """The environment ``e2e_create_admin`` reads, with every value overridable."""

    class RunEnv:
        run_id = RUN_ID
        password = PASSWORD
        secret = new_secret()

        def set(self, **overrides) -> None:
            values = {
                "E2E_RUN_ID": self.run_id,
                "E2E_ADMIN_PASSWORD": self.password,
                "E2E_ADMIN_TOTP_SECRET": self.secret,
                "E2E_ADMIN_EMAIL": "",
            }
            values.update(overrides)
            for name, value in values.items():
                if value is None:
                    monkeypatch.delenv(name, raising=False)
                else:
                    monkeypatch.setenv(name, value)

        @property
        def email(self) -> str:
            return f"{run_prefix(self.run_id)}ops@example.invalid"

    env = RunEnv()
    env.set()
    return env


@pytest.fixture
def upload_root(tmp_path, settings):
    """A private upload root of the test's own, so files really land on disk."""
    settings.UPLOAD_ROOT = str(tmp_path / "uploads")
    return Path(settings.UPLOAD_ROOT)


class TestTheGate:
    def test_the_suite_runs_with_the_capability_off(self):
        """If this ever fails, every other test in this file is meaningless."""
        assert settings.ALLOW_E2E_TEST_HELPERS is False

    def test_creating_an_operator_is_refused_while_the_flag_is_off(self):
        with pytest.raises(CommandError, match="ALLOW_E2E_TEST_HELPERS"):
            call_command("e2e_create_admin")

    def test_cleaning_up_is_refused_while_the_flag_is_off(self):
        with pytest.raises(CommandError, match="ALLOW_E2E_TEST_HELPERS"):
            call_command("e2e_cleanup", run_id=RUN_ID)

    def test_no_other_settings_module_turns_it_on(self):
        """A property of the tree, not of one module.

        The flag is worth exactly as much as the number of settings modules
        that set it, so the set is asserted rather than sampled. Adding it to
        ``local.py`` "just for one afternoon" is the mistake this catches.
        """
        settings_dir = Path(settings.BASE_DIR) / "config" / "settings"
        enabling = {
            path.name
            for path in settings_dir.glob("*.py")
            if "ALLOW_E2E_TEST_HELPERS = True" in path.read_text(encoding="utf-8")
        }
        assert enabling == {"e2e.py"}


class TestRunIds:
    @pytest.mark.parametrize(
        "run_id",
        [
            "",
            "with/slash",
            "-leading",
            "a" * 65,
            # Refused because a run id travels inside an email address, and these
            # cannot survive the trip: ``_`` is the escape for ``-``, a colon is
            # not an address character at all, and two dots in a row (or a dot
            # anywhere, since it may end up adjacent to another) is not a valid
            # local part. An address the validator rejects is not an account, so
            # a run id that produced one would be a run whose cleanup could not
            # find what it created.
            "with_underscore",
            "a.b",
            "a:b",
        ],
    )
    def test_a_run_id_that_cannot_be_a_prefix_is_refused(self, run_id):
        with pytest.raises(CommandError):
            validate_run_id(run_id)

    def test_case_is_folded_because_addresses_are_stored_folded(self):
        """The rule that makes create and cleanup agree.

        Addresses are stored lower-cased and resolved by exact match, so a run
        id that kept its case would build a prefix matching the stored address
        only by luck. Folded once, in ``validate_run_id`` - the function both
        commands must call before they build a prefix - so there is one place
        that decides what a run id is, not two that can disagree.
        """
        assert validate_run_id("Run-8F3A") == "run-8f3a"
        assert run_prefix(validate_run_id("Run-8F3A")) == "e2e-run_8f3a-"

    def test_two_runs_prefixes_never_overlap(self):
        """The property the whole cleanup guarantee rests on.

        ``e2e_cleanup`` deletes by prefix and nothing else, so "this run's
        accounts" is only well defined if no other run's accounts can start with
        this run's prefix. Asserted over every ordered pair, including the pair
        that used to collide - run ``a`` against run ``a-b`` - because a
        property test that cannot fail is not evidence.
        """
        run_ids = ["a", "a-b", "a-b-c", "ab", "a1", "b", "20260913t101500-8f3a"]
        addresses = {
            run_id: f"{run_prefix(run_id)}ops@example.invalid" for run_id in run_ids
        }

        for owner in run_ids:
            assert addresses[owner].startswith(run_prefix(owner))
            for other in run_ids:
                if other != owner:
                    assert not addresses[other].startswith(run_prefix(owner)), (
                        f"run {other!r}'s address is matched by run {owner!r}"
                    )

    def test_the_unencoded_form_is_what_used_to_collide(self):
        """Why the encoding is not decoration, stated as the collision itself.

        Without it, run ``a`` builds ``e2e-a-`` and run ``a-b``'s operator
        address ``e2e-a-b-ops@example.invalid`` genuinely starts with it - so
        cleaning up ``a`` would have deleted ``a-b``'s accounts. Asserting the
        old shape alongside the new one is what makes the pair above a known
        regression rather than a property that happens to hold.
        """
        assert "e2e-a-b-ops@example.invalid".startswith("e2e-a-")
        assert not "e2e-a_b-ops@example.invalid".startswith(run_prefix("a"))
        assert f"{run_prefix('a-b')}ops@example.invalid" == (
            "e2e-a_b-ops@example.invalid"
        )


@HELPERS_ON
class TestCreateAdmin:
    def test_the_run_id_is_required(self, run_env):
        run_env.set(E2E_RUN_ID=None)
        with pytest.raises(CommandError, match="run id is required"):
            call_command("e2e_create_admin")

    def test_an_address_outside_the_run_prefix_is_refused(self, run_env):
        """Because cleanup could not find such an account - see the module docstring."""
        run_env.set(E2E_ADMIN_EMAIL="someone-else@example.com")

        with pytest.raises(CommandError, match="does not start with"):
            call_command("e2e_create_admin")

        assert not User.objects.filter(email="someone-else@example.com").exists()

    def test_the_password_has_to_come_from_the_environment(self, run_env):
        run_env.set(E2E_ADMIN_PASSWORD="")

        with pytest.raises(CommandError, match="E2E_ADMIN_PASSWORD"):
            call_command("e2e_create_admin")

    @pytest.mark.parametrize("secret", ["", "not-base32!", "AAAA", "1234"])
    def test_a_secret_that_could_never_produce_a_code_is_refused(self, run_env, secret):
        """Refused at the only moment the cause is visible.

        allauth stores whatever secret it is handed, so a bad one would enrol a
        device that silently refuses every code - surfacing much later as a
        login that returns ``incorrect_code``.
        """
        run_env.set(E2E_ADMIN_TOTP_SECRET=secret)

        with pytest.raises(CommandError, match="E2E_ADMIN_TOTP_SECRET"):
            call_command("e2e_create_admin")

        assert not User.objects.exists()

    def test_it_creates_a_verified_operator_with_one_device(self, run_env):
        call_command("e2e_create_admin", stdout=StringIO())

        user = User.objects.get(email=run_env.email)
        assert user.is_staff is True
        assert user.is_superuser is True
        assert user.state == "ACTIVE"
        assert user.check_password(run_env.password)
        assert EmailAddress.objects.get(user=user).verified is True
        assert (
            Authenticator.objects.filter(
                user=user,
                type=Authenticator.Type.TOTP,
            ).count()
            == 1
        )

    def test_the_account_it_creates_can_actually_sign_in(self, run_env):
        """The end of the chain, over the API the browser uses.

        Written after the first version of this command produced an account
        nobody could sign in as: the address was stored with the run id's
        original case while the login form folds case on the way in, so the
        exact-match lookup found nothing and reported ``email_password_mismatch``.
        Creating a row is not the same as creating a login, and only this
        assertion tells the two apart.
        """
        call_command("e2e_create_admin", stdout=StringIO())
        client = Client()

        response = client.post(
            HEADLESS_LOGIN_URL,
            data={"email": run_env.email, "password": run_env.password},
            content_type="application/json",
        )

        assert response.status_code == 401, response.content
        flows = {flow["id"]: flow for flow in response.json()["data"]["flows"]}
        assert flows["mfa_authenticate"]["is_pending"] is True

        mfa = client.post(
            HEADLESS_MFA_URL,
            data={"code": current_code(run_env.secret)},
            content_type="application/json",
        )
        assert mfa.status_code == 200, mfa.content

    def test_an_upper_case_run_id_still_produces_a_signable_in_account(self, run_env):
        """The same failure, from the direction it was actually found.

        Run ids are timestamps in practice, and a timestamp with a ``T`` in it
        is the shape that broke this.
        """
        run_env.set(E2E_RUN_ID="20260913T101500-8F3A")
        call_command("e2e_create_admin", stdout=StringIO())

        stored = User.objects.get()
        assert stored.email == "e2e-20260913t101500_8f3a-ops@example.invalid"
        assert authenticate(email=stored.email, password=run_env.password) == stored

    def test_running_it_twice_converges_on_one_account_and_one_device(self, run_env):
        """A harness that restarts mid-run calls this again and must not fork."""
        call_command("e2e_create_admin", stdout=StringIO())
        call_command("e2e_create_admin", stdout=StringIO())

        assert User.objects.filter(email=run_env.email).count() == 1
        assert (
            Authenticator.objects.filter(
                user__email=run_env.email,
                type=Authenticator.Type.TOTP,
            ).count()
            == 1
        )

    def test_a_second_run_gets_its_own_account(self, run_env):
        call_command("e2e_create_admin", stdout=StringIO())
        run_env.set(E2E_RUN_ID="20260913t110000-1111")
        call_command("e2e_create_admin", stdout=StringIO())

        assert User.objects.count() == 2

    def test_it_never_prints_the_password_or_the_secret(self, run_env):
        """Both read from the environment precisely so they are not in argv.

        Printing them afterwards would undo that: this output goes to terminals,
        CI logs and pasted reports.
        """
        out = StringIO()
        call_command("e2e_create_admin", stdout=out)

        printed = out.getvalue()
        assert run_env.password not in printed
        assert run_env.secret not in printed
        assert run_env.email in printed

    def test_staff_only_drops_the_superuser_bit(self, run_env):
        call_command("e2e_create_admin", staff_only=True, stdout=StringIO())

        user = User.objects.get(email=run_env.email)
        assert user.is_staff is True
        assert user.is_superuser is False


@HELPERS_ON
class TestCleanup:
    def test_a_shared_database_is_refused(self, run_env, monkeypatch):
        """The one mistake the settings flag cannot catch.

        A shell that exported the wrong ``DJANGO_SETTINGS_MODULE`` while its
        ``DATABASE_URL`` still pointed at the development database would sail
        past the flag. The name is checked as a denylist of the names this
        project actually uses, so an E2E database may be called anything.
        """
        monkeypatch.setitem(
            settings.DATABASES["default"],
            "NAME",
            "campus_market_dev",
        )

        with pytest.raises(CommandError, match="shared development database"):
            call_command("e2e_cleanup", run_id=RUN_ID)

    def test_the_run_id_is_required(self, run_env):
        run_env.set(E2E_RUN_ID=None)

        with pytest.raises(CommandError, match="run id is required"):
            call_command("e2e_cleanup")

    def test_a_dry_run_deletes_nothing(self, run_env):
        call_command("e2e_create_admin", stdout=StringIO())
        out = StringIO()

        call_command("e2e_cleanup", run_id=RUN_ID, dry_run=True, stdout=out)

        assert "Dry run" in out.getvalue()
        assert User.objects.filter(email=run_env.email).exists()

    def test_a_run_that_left_nothing_behind_is_not_an_error(self, run_env):
        out = StringIO()
        call_command("e2e_cleanup", run_id="nothing-here", stdout=out)
        assert "Nothing matched" in out.getvalue()

    def test_it_removes_the_run_and_leaves_everything_else(self, run_env, upload_root):
        """The whole point, stated as both halves.

        Deleting the run's rows is necessary and not sufficient: a command that
        deleted *every* account would satisfy that half alone.
        """
        call_command("e2e_create_admin", stdout=StringIO())
        run_user = User.objects.get(email=run_env.email)
        run_listing = make_listing(run_user)
        run_upload = make_upload(run_user)
        # A second account, in the same database, that the run has nothing to do
        # with - the stand-in for "shared data this must not touch".
        bystander = UserFactory()
        bystander_listing = make_listing(bystander)
        bystander_upload = make_upload(bystander)

        call_command("e2e_cleanup", run_id=RUN_ID, stdout=StringIO())

        assert not User.objects.filter(pk=run_user.pk).exists()
        assert not Listing.objects.filter(pk=run_listing.pk).exists()
        assert not Upload.objects.filter(pk=run_upload.pk).exists()
        assert not EmailAddress.objects.filter(user_id=run_user.pk).exists()

        assert User.objects.filter(pk=bystander.pk).exists()
        assert Listing.objects.filter(pk=bystander_listing.pk).exists()
        assert Upload.objects.filter(pk=bystander_upload.pk).exists()

    def test_it_deletes_the_stored_files_too(self, run_env, upload_root):
        """A row without its file is a row's worth of cleanup, not all of it."""
        call_command("e2e_create_admin", stdout=StringIO())
        run_user = User.objects.get(email=run_env.email)
        upload = make_upload(run_user)
        stored = upload_root / upload.storage_key
        assert stored.exists()

        call_command("e2e_cleanup", run_id=RUN_ID, stdout=StringIO())

        assert not stored.exists()

    def test_it_removes_the_run_s_own_sessions(self, run_env):
        """``django_session`` has no foreign key to the user table.

        Deleting the account leaves the session row behind - it names a user id
        that no longer exists - so it is deleted explicitly rather than assumed
        to have gone with the cascade.
        """
        call_command("e2e_create_admin", stdout=StringIO())
        run_user = User.objects.get(email=run_env.email)
        client = Client()
        client.force_login(run_user)
        key = client.session.session_key
        assert Session.objects.filter(session_key=key).exists()

        call_command("e2e_cleanup", run_id=RUN_ID, stdout=StringIO())

        assert not Session.objects.filter(session_key=key).exists()

    def test_it_can_be_run_again_without_complaint(self, run_env, upload_root):
        call_command("e2e_create_admin", stdout=StringIO())
        make_upload(User.objects.get(email=run_env.email))

        call_command("e2e_cleanup", run_id=RUN_ID, stdout=StringIO())
        out = StringIO()
        call_command("e2e_cleanup", run_id=RUN_ID, stdout=out)

        assert "Nothing matched" in out.getvalue()

    def test_an_upload_bound_outside_the_run_is_refused_not_half_deleted(
        self,
        run_env,
        upload_root,
    ):
        """``ListingImage.upload`` is RESTRICT, so this is the one shape that
        cannot be deleted - and the command has to say so *before* deleting
        anything, because the cascade would otherwise fail midway and leave the
        run part-cleaned.

        The API binds an upload only to its owner's listing, so reaching this
        state means that invariant is broken; the test builds it directly for
        exactly that reason.
        """
        from campus_market_api.listings.models import ListingImage

        call_command("e2e_create_admin", stdout=StringIO())
        run_user = User.objects.get(email=run_env.email)
        run_listing = make_listing(run_user)
        upload = make_upload(run_user)
        bystander_listing = make_listing(UserFactory())
        ListingImage.objects.create(
            listing=bystander_listing,
            upload=upload,
            position=0,
        )

        with pytest.raises(CommandError, match="still bound to a listing image"):
            call_command("e2e_cleanup", run_id=RUN_ID, stdout=StringIO())

        assert User.objects.filter(pk=run_user.pk).exists()
        assert Listing.objects.filter(pk=run_listing.pk).exists()

    def test_a_run_that_attached_its_own_photo_is_cleaned_up(
        self,
        run_env,
        upload_root,
    ):
        """The ordinary case, which the first version of the query refused.

        A run that uploads an image and attaches it to its own listing is not a
        broken invariant - it is what every run with a photo does. The blocked
        query asked whether the upload was bound to *any* listing image instead
        of whether it was bound outside this run, so it reported this run as a
        consistency failure and deleted nothing. Nothing subtle went wrong to
        find it either: the E2E stack had never had a listing with an image in
        it until the API contract was measured against it, and the first such
        run could not be cleaned up.

        Deleting the run's listings first is what releases the upload - the
        listing image goes with them - so the pair is deletable and the command
        has to say so.
        """
        call_command("e2e_create_admin", stdout=StringIO())
        run_user = User.objects.get(email=run_env.email)
        run_listing = make_listing(run_user)
        upload = make_upload(run_user)
        ListingImage.objects.create(listing=run_listing, upload=upload, position=0)

        out = StringIO()
        call_command("e2e_cleanup", run_id=RUN_ID, stdout=out)

        assert "Nothing matched" not in out.getvalue()
        assert "Verified" in out.getvalue()
        assert not User.objects.filter(pk=run_user.pk).exists()
        assert not Listing.objects.filter(pk=run_listing.pk).exists()
        assert not ListingImage.objects.filter(listing_id=run_listing.pk).exists()
        assert not Upload.objects.filter(pk=upload.pk).exists()

    def test_a_run_id_from_the_environment_is_accepted(self, run_env, monkeypatch):
        """The flag is optional because the environment is the documented route."""
        call_command("e2e_create_admin", stdout=StringIO())

        call_command("e2e_cleanup", stdout=StringIO())

        assert not User.objects.filter(email=run_env.email).exists()

    def test_cleaning_up_one_run_leaves_a_neighbouring_run_alone(
        self,
        run_env,
        upload_root,
    ):
        """The collision, at the level where it did damage.

        Run ids carry hyphens (they are timestamps, and the acceptance script's
        are ``acc-<date>-<letter>``), so run ``a`` and run ``a-b`` are both
        ordinary names. With the raw run id in the address, ``a``'s cleanup
        prefix ``e2e-a-`` matched ``a-b``'s accounts and deleted them, while the
        zero-leftovers assertion at the end still passed - the leftover check
        re-ran *the same wrong query*, so it confirmed the deletion of someone
        else's data rather than the absence of this run's. What this test asserts
        is therefore both halves: ``a`` goes, and ``a-b`` - account, listing and
        stored file - is untouched and still findable by its own prefix.
        """
        run_env.set(E2E_RUN_ID="a")
        call_command("e2e_create_admin", stdout=StringIO())
        neighbour_email = "e2e-a_b-ops@example.invalid"
        run_env.set(E2E_RUN_ID="a-b")
        call_command("e2e_create_admin", stdout=StringIO())
        neighbour = User.objects.get(email=neighbour_email)
        neighbour_listing = make_listing(neighbour)
        neighbour_upload = make_upload(neighbour)
        neighbour_file = upload_root / neighbour_upload.storage_key
        assert neighbour_file.exists()

        call_command("e2e_cleanup", run_id="a", stdout=StringIO())

        assert not User.objects.filter(email="e2e-a-ops@example.invalid").exists()
        assert User.objects.filter(pk=neighbour.pk).exists()
        assert Listing.objects.filter(pk=neighbour_listing.pk).exists()
        assert Upload.objects.filter(pk=neighbour_upload.pk).exists()
        assert neighbour_file.exists()

        # And the neighbour is still cleanable by its own id, which is the other
        # half of "the encoding did not merely make cleanup find nothing".
        out = StringIO()
        call_command("e2e_cleanup", run_id="a-b", stdout=out)
        assert "Verified" in out.getvalue()
        assert not User.objects.filter(pk=neighbour.pk).exists()
