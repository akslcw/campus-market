"""Create an operator account without inventing a default password.

F06 requires that the project ships no default credentials. The usual way this
requirement is broken is a seeds script with ``admin``/``admin`` in it, or a
command that falls back to a "temporary" password when one is not supplied.

This command does neither:

* The password is either typed at an interactive prompt (with confirmation) or
  the account is created with an **unusable** password, so there is no password
  to guess until someone sets one through allauth's reset flow.
* The email address is created pre-verified, because an operator is provisioned
  out of band and allauth's mandatory verification would otherwise lock them
  out of their own admin.
* No TOTP device is created. Enrollment is what the staff middleware forces on
  first admin visit, and generating a shared secret here would be a second,
  weaker provisioning path.
"""

from __future__ import annotations

from allauth.account.models import EmailAddress
from django.core.management.base import BaseCommand
from django.core.management.base import CommandError
from django.db import transaction

from campus_market_api.users.models import User
from campus_market_api.users.models import UserState


class Command(BaseCommand):
    help = (
        "Create or update an operator (staff) account. Never sets a default password."
    )

    def add_arguments(self, parser):
        parser.add_argument("email", help="Operator email address (login identifier).")
        parser.add_argument(
            "--nickname",
            default="",
            help="Display nickname. Defaults to the local part of the email.",
        )
        parser.add_argument(
            "--superuser",
            action="store_true",
            help="Grant superuser rights (all permissions).",
        )
        parser.add_argument(
            "--no-password",
            action="store_true",
            help=(
                "Do not prompt for a password; create the account with an "
                "unusable password to be set later via the reset flow."
            ),
        )

    def handle(self, *args, **options):
        email = options["email"].strip().lower()
        if not email or "@" not in email:
            raise CommandError("A valid email address is required.")

        password = None
        if not options["no_password"]:
            password = self._prompt_password()

        with transaction.atomic():
            user, created = User.objects.get_or_create(
                email=email,
                defaults={
                    "nickname": options["nickname"] or email.split("@")[0],
                    "is_staff": True,
                    "is_superuser": bool(options["superuser"]),
                    "state": UserState.ACTIVE,
                },
            )
            if not created:
                user.is_staff = True
                if options["superuser"]:
                    user.is_superuser = True
                user.state = UserState.ACTIVE
                user.save(update_fields=["is_staff", "is_superuser", "state"])

            if password:
                user.set_password(password)
            elif created:
                # No password exists until someone sets one. ``set_unusable_password``
                # is not a blank password: allauth's login will refuse it.
                user.set_unusable_password()
            user.save()

            EmailAddress.objects.update_or_create(
                user=user,
                email=user.email,
                defaults={"verified": True, "primary": True},
            )

        verb = "Created" if created else "Updated"
        self.stdout.write(
            self.style.SUCCESS(
                f"{verb} operator {user.email} "
                f"(superuser={user.is_superuser}, state={user.state}).",
            ),
        )
        self.stdout.write(
            "No TOTP device exists yet. The first visit to the admin will "
            "require enrollment before anything else is reachable.",
        )

    def _prompt_password(self) -> str:
        # Both local: ``getpass`` reads the terminal, which only this branch
        # does, and the validator pulls in the whole auth app - which the
        # non-interactive path of this command must not require.
        import getpass  # noqa: PLC0415

        from django.contrib.auth import password_validation  # noqa: PLC0415

        password = getpass.getpass("Password: ")
        confirmation = getpass.getpass("Password (again): ")
        if password != confirmation:
            raise CommandError("The two passwords do not match.")
        if not password:
            raise CommandError(
                "An empty password is not accepted. Use --no-password for an "
                "account with no usable password.",
            )
        try:
            password_validation.validate_password(password)
        except Exception as exc:
            raise CommandError(f"Password rejected: {exc}") from exc
        return password
