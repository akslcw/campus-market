"""Settings that would fail quietly.

A settings mistake usually shows up as a 500 at request time or, worse, as data
written somewhere nobody looks. The values asserted here are the ones where
being wrong is not loud.
"""

from __future__ import annotations

from pathlib import Path

from django.conf import settings

from campus_market_api.uploads.storage import get_private_storage


class TestUploadRoot:
    def test_the_root_is_an_absolute_path(self):
        """A relative root resolves against the process's working directory.

        That is the failure this guards: ``FileSystemStorage(location="")``
        writes wherever the server was started from, so the same deployment
        started two ways has two sets of files - and neither is the one the
        operator backs up.
        """
        assert Path(settings.UPLOAD_ROOT).is_absolute()

    def test_the_root_is_not_empty(self):
        """An empty value is not the same as an unset one.

        ``django-environ`` returns ``""`` for ``UPLOAD_ROOT=`` rather than
        falling back to the default, so an empty value in a ``.env`` file used
        to mean "the current directory".
        """
        assert settings.UPLOAD_ROOT
        assert settings.UPLOAD_ROOT.strip()

    def test_the_storage_root_matches_the_setting(self):
        storage = get_private_storage()
        assert Path(storage.location).is_absolute()
        assert Path(storage.location) == Path(settings.UPLOAD_ROOT)

    def test_the_root_is_not_the_working_directory(self):
        """The specific symptom, asserted directly."""
        assert Path(settings.UPLOAD_ROOT).resolve() != Path.cwd().resolve()

    def test_the_root_is_not_the_media_root(self):
        """Uploads are private and must never be reachable as static files."""
        assert (
            Path(settings.UPLOAD_ROOT).resolve() != Path(settings.MEDIA_ROOT).resolve()
        )


class TestUploadLimits:
    def test_there_is_a_byte_ceiling(self):
        assert settings.UPLOAD_MAX_BYTES > 0

    def test_there_is_a_pixel_ceiling(self):
        """Bounds decompression bombs: a small file can decode into gigabytes."""
        assert settings.UPLOAD_MAX_IMAGE_PIXELS > 0


class TestTheDatabaseIsPostgres:
    def test_tests_do_not_run_on_sqlite(self):
        """The project's concurrency and constraint guarantees are PostgreSQL's.

        SQLite would accept most of the suite while proving none of the row
        locks, ``RESTRICT`` deletes or check constraints the design relies on.
        """
        assert (
            settings.DATABASES["default"]["ENGINE"] == "django.db.backends.postgresql"
        )


class TestVerificationIsMandatory:
    def test_an_unverified_account_cannot_sign_in(self):
        """F01's trade gate depends on this, not on a view remembering to check."""
        assert settings.ACCOUNT_EMAIL_VERIFICATION == "mandatory"

    def test_login_on_confirmation_is_off(self):
        """Confirming the address must not also establish a session.

        The web client drives the next step explicitly, so a confirmation link
        that silently logged the user in would skip the client's own state
        handling. Read through allauth's ``app_settings`` rather than
        ``django.conf.settings``: the project does not override this, so the
        value that actually applies is allauth's default.
        """
        from allauth.account import app_settings as account_settings

        assert account_settings.LOGIN_ON_EMAIL_CONFIRMATION is False

    def test_the_project_supplies_its_own_account_adapter(self):
        """Where the email-only user manager and the verification rules hook in."""
        assert (
            settings.ACCOUNT_ADAPTER
            == "campus_market_api.users.adapters.AccountAdapter"
        )

    def test_an_unknown_address_sends_a_notice(self):
        """Anti-enumeration with a courtesy: the response is identical either way.

        Asserted as a setting *and* behaviour in ``test_accounts_flow``; here it
        is pinned so a flip is visible as a deliberate decision rather than a
        silent change in what the reset endpoint does.
        """
        from allauth.account import app_settings as account_settings

        assert account_settings.EMAIL_UNKNOWN_ACCOUNTS is True
