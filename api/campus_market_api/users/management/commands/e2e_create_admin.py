"""Provision the operator account an E2E run signs in with.

Why a management command and not an endpoint
--------------------------------------------
The browser chain has to log in as an operator whose TOTP secret the test
harness already knows - it types the code itself. Producing that account means
choosing a shared secret, and anything on the HTTP surface that chooses a TOTP
secret for an arbitrary account is an authentication bypass by another name. So
the capability lives outside the request path entirely: it is a management
command, gated by ``settings.ALLOW_E2E_TEST_HELPERS``, which is true in exactly
one settings module (``config.settings.e2e``, whose database is disposable).

Why the secret comes from the environment
-----------------------------------------
Arguments are visible to every user on the machine through ``ps``. A TOTP shared
secret passed as ``--totp-secret`` would be readable by anyone who can run
``ps`` at the wrong moment, so there is no such flag: the secret and the
password are read from the environment only, and neither is ever written to
stdout. What the command prints is limited to facts that are already public -
the address, the role, and whether a device was enrolled.

Why the address must carry the run prefix
-----------------------------------------
``e2e_cleanup`` finds a run's accounts by their address prefix. An account this
command created without that prefix would be an account cleanup could not find,
which is precisely the leftover that must not exist - so the prefix is enforced
here rather than trusted. The two commands are one mechanism: create what
cleanup can find, and clean up everything create can make.
"""

from __future__ import annotations

import base64
import binascii
import os

from allauth.account.models import EmailAddress
from allauth.mfa.models import Authenticator
from allauth.mfa.totp.internal.auth import TOTP
from django.conf import settings
from django.core.management.base import BaseCommand
from django.core.management.base import CommandError
from django.db import transaction

from campus_market_api.users.management.commands.e2e_cleanup import RUN_ID_ENV
from campus_market_api.users.management.commands.e2e_cleanup import run_prefix
from campus_market_api.users.management.commands.e2e_cleanup import validate_run_id
from campus_market_api.users.models import User
from campus_market_api.users.models import UserState

EMAIL_ENV = "E2E_ADMIN_EMAIL"
# Names of environment variables, not credentials. The values never appear in
# this file - S105 cannot tell the difference between a variable holding a
# password and a variable holding the *name* of the variable that holds one.
PASSWORD_ENV = "E2E_ADMIN_PASSWORD"  # noqa: S105
SECRET_ENV = "E2E_ADMIN_TOTP_SECRET"  # noqa: S105

# The shortest secret allauth's own generator would produce is 20 bytes of
# entropy, so anything much shorter is a mistake rather than a choice.
MIN_SECRET_BYTES = 10

DEFAULT_ADDRESS_SUFFIX = "ops@example.invalid"


def decode_secret(secret: str) -> bytes:
    """Return the raw bytes of a base32 TOTP secret, or explain why not.

    Checked here instead of letting ``TOTP.activate`` store whatever it was
    given: allauth stores the secret as written, so a secret in the wrong
    alphabet or with its padding stripped would enrol a device that no client
    can ever produce a valid code for. That failure would surface much later,
    as a login that mysteriously returns ``incorrect_code``, so it is worth
    refusing at the only moment the cause is still visible.
    """
    if not secret:
        raise CommandError(f"{SECRET_ENV} is empty.")
    try:
        raw = base64.b32decode(secret.upper(), casefold=True)
    except (binascii.Error, ValueError) as exc:
        raise CommandError(
            f"{SECRET_ENV} is not valid base32: {exc}. Use the value an "
            "authenticator app would accept - uppercase A-Z and digits 2-7.",
        ) from exc
    if len(raw) < MIN_SECRET_BYTES:
        raise CommandError(
            f"{SECRET_ENV} decodes to {len(raw)} bytes; at least "
            f"{MIN_SECRET_BYTES} are required.",
        )
    return raw


class Command(BaseCommand):
    help = (
        "Create or update the operator account for an isolated E2E run, with a "
        "caller-supplied TOTP secret. Requires ALLOW_E2E_TEST_HELPERS."
    )

    def add_arguments(self, parser):
        parser.add_argument(
            "--staff-only",
            action="store_true",
            help=(
                "Create a staff account that is not a superuser. The default is "
                "a superuser, which is what the review chain needs."
            ),
        )

    def handle(self, *args, **options):
        if not settings.ALLOW_E2E_TEST_HELPERS:
            raise CommandError(
                "ALLOW_E2E_TEST_HELPERS is off. This command creates accounts "
                "with a chosen TOTP secret, so it only runs against a "
                "disposable database - use DJANGO_SETTINGS_MODULE="
                "config.settings.e2e.",
            )

        run_id = validate_run_id(os.environ.get(RUN_ID_ENV, ""))
        prefix = run_prefix(run_id)

        # Lower-cased, always, and not for tidiness: addresses are stored
        # lower-cased (``AccountAdapter.clean_email``) and Django resolves a
        # login by exact match on the address. An account stored with an
        # upper-case letter would be an account nobody could sign in as - the
        # login form folds case on the way in and would simply not find it.
        email = (
            os.environ.get(EMAIL_ENV, "").strip() or f"{prefix}{DEFAULT_ADDRESS_SUFFIX}"
        ).lower()
        if not email.startswith(prefix):
            raise CommandError(
                f"{EMAIL_ENV}={email!r} does not start with this run's prefix "
                f"{prefix!r}. Cleanup finds a run's accounts by that prefix, so "
                "an account created outside it could not be removed.",
            )

        password = os.environ.get(PASSWORD_ENV, "")
        if not password:
            raise CommandError(
                f"{PASSWORD_ENV} is empty. The operator has to be able to log "
                "in, and this command will not invent a password.",
            )

        # Deliberately *not* run through AUTH_PASSWORD_VALIDATORS. Those rules
        # exist to protect a person's account; this one is deleted with the run,
        # in a database that is destroyed with the stack. Applying them here
        # would only add a way for a harness to fail on a password the login
        # endpoint accepts perfectly well.
        secret = os.environ.get(SECRET_ENV, "")
        decode_secret(secret)

        with transaction.atomic():
            user = self._provision(email, password, superuser=not options["staff_only"])
            devices = self._enrol(user, secret)

        # Everything below is safe to print: no password, no secret.
        self.stdout.write(
            self.style.SUCCESS(
                f"Operator {user.email} ready "
                f"(superuser={user.is_superuser}, state={user.state}, "
                f"totp_devices={devices}).",
            ),
        )
        self.stdout.write(
            f"Password and TOTP secret were read from ${PASSWORD_ENV} and "
            f"${SECRET_ENV} and are not printed.",
        )

    def _provision(self, email: str, password: str, *, superuser: bool) -> User:
        user, created = User.objects.get_or_create(
            email=email,
            defaults={
                "nickname": email.split("@", 1)[0],
                "is_staff": True,
                "is_superuser": superuser,
                "is_active": True,
                "state": UserState.ACTIVE,
            },
        )
        if not created:
            # Re-running has to converge on the same account rather than fail:
            # a harness that restarts mid-run will call this again, and it needs
            # the password and role it asked for, not the ones from last time.
            user.is_staff = True
            user.is_superuser = superuser
            user.is_active = True
            user.state = UserState.ACTIVE
        user.set_password(password)
        user.save()

        # Pre-verified for the same reason ``createadmin`` does it: allauth's
        # verification is mandatory, and a verification mail is a step the
        # harness would have to walk before it could test anything else.
        EmailAddress.objects.update_or_create(
            user=user,
            email=user.email,
            defaults={"verified": True, "primary": True},
        )
        return user

    def _enrol(self, user: User, secret: str) -> int:
        """Attach ``secret`` as the account's only TOTP device."""
        # Replaced rather than added to. Two devices would mean two secrets, and
        # the harness only knows one of them - whichever allauth happened to
        # match first would decide whether the run works.
        Authenticator.objects.filter(
            user=user,
            type=Authenticator.Type.TOTP,
        ).delete()
        TOTP.activate(user, secret)
        return Authenticator.objects.filter(
            user=user,
            type=Authenticator.Type.TOTP,
        ).count()
