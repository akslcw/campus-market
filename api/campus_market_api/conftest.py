"""Shared fixtures.

Some of these are load-bearing rather than conveniences:

* ``_isolated_cache`` clears the Valkey database the tests use, because allauth
  stores both its rate-limit counters and its TOTP replay markers there. A
  counter left over from the previous test would make a later test's login fail
  for a reason that has nothing to do with what it is testing.
* ``_isolated_uploads`` points ``UPLOAD_ROOT`` at a per-test directory, so a
  test that uploads a file cannot leave bytes behind or read another test's.
* ``admin_client`` / ``staff_client`` replace pytest-django's ``admin_client``.
  The stock fixture is built for the default user model (it passes a username
  positionally, which this project's email-only manager does not accept) and it
  would create an operator *without* a TOTP device - an operator that the staff
  enrollment middleware correctly refuses to let into the admin. Tests that
  want to reach the admin have to look like an operator who can.
"""

import pytest
from django.conf import settings
from django.contrib.sites.models import Site
from django.core.cache import cache
from django.test import Client

from campus_market_api.users.models import User
from campus_market_api.users.tests.factories import StaffUserFactory
from campus_market_api.users.tests.factories import UserFactory
from campus_market_api.users.tests.mfa import enable_totp


def seed_site() -> None:
    """Re-assert the single ``Site`` row (name drives allauth mail subjects)."""
    Site.objects.update_or_create(
        id=settings.SITE_ID,
        defaults={"domain": "localhost", "name": "Campus Market API"},
    )


@pytest.fixture(scope="session", autouse=True)
def _seed_site_session(django_db_setup, django_db_blocker):
    """The reused test DB may carry a flushed/foreign ``Site``; re-seed once.

    ``TransactionTestCase`` flushes every table - including ``django_site`` -
    so a later run over ``--reuse-db`` could start from a DB whose site name is
    ``example.com``, the Django fallback. Sessions start by re-asserting the
    migrated row so the mail-subject tests are stable regardless of which
    transaction-mode tests ran in a previous invocation.
    """
    with django_db_blocker.unblock():
        seed_site()


@pytest.fixture(autouse=True)
def _media_storage(settings, tmpdir) -> None:
    settings.MEDIA_ROOT = tmpdir.strpath


@pytest.fixture(autouse=True)
def _isolated_uploads(settings, tmpdir) -> None:
    settings.UPLOAD_ROOT = tmpdir.join("uploads").strpath


@pytest.fixture(autouse=True)
def _isolated_cache():
    cache.clear()
    yield
    cache.clear()


# --------------------------------------------------------------------------- #
# accounts
# --------------------------------------------------------------------------- #


@pytest.fixture
def user(db) -> User:
    return UserFactory()


@pytest.fixture
def verified_user(db) -> User:
    """A signed-up, address-confirmed, active account."""
    return UserFactory(verified=True)


@pytest.fixture
def operator(db) -> User:
    """A staff account with **no** TOTP device.

    Deliberately without one: the gap between this fixture and
    ``staff_client`` is exactly what the enrollment tests assert on.
    """
    return StaffUserFactory()


@pytest.fixture
def superuser(db) -> User:
    """An operator that can actually reach the admin."""
    account = StaffUserFactory(
        email="admin@example.com",
        nickname="Admin",
        is_superuser=True,
    )
    enable_totp(account)
    return account


@pytest.fixture
def staff_client(superuser) -> Client:
    client = Client()
    client.force_login(superuser)
    return client


@pytest.fixture
def admin_client(staff_client) -> Client:
    """Alias kept so the template's admin tests keep working."""
    return staff_client


@pytest.fixture
def auth_client(verified_user) -> Client:
    client = Client()
    client.force_login(verified_user)
    return client


@pytest.fixture
def unverified_client(db) -> Client:
    client = Client()
    client.force_login(UserFactory())
    return client
