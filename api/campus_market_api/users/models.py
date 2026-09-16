"""Accounts: the user, and the block relation between two users.

Field set and constraints follow DOMAIN_DESIGN.md section 4.1. Two things are
worth calling out because they are easy to get subtly wrong:

* ``email`` is the login identifier and must be unique **case-insensitively**.
  A plain ``unique=True`` column constraint is case-sensitive in PostgreSQL, so
  ``A@x.com`` and ``a@x.com`` would be two accounts. The functional unique
  constraint below closes that, and ``AccountAdapter.clean_email`` normalises
  case on the way in so the collision surfaces as a normal validation error
  rather than an IntegrityError.

* ``state``/``state_reason``/``state_changed_at`` are operator evidence. They
  are read-only in the admin for now: the ban/unban flow (O02) has to go
  through the domain service, and exposing them as editable admin fields in the
  meantime would create exactly the back-office bypass that F06 forbids.
"""

from __future__ import annotations

from typing import TYPE_CHECKING
from typing import ClassVar

from django.contrib.auth.models import AbstractUser
from django.db import models
from django.db.models import CharField
from django.db.models import EmailField
from django.db.models import F
from django.db.models import Q
from django.db.models import UniqueConstraint
from django.db.models.functions import Lower
from django.urls import reverse
from django.utils import timezone
from django.utils.translation import gettext_lazy as _

from .managers import UserManager

if TYPE_CHECKING:
    # ``set_state`` takes the moment the change happened, so that a caller can
    # pass one timestamp for a whole batch; nothing constructs a ``datetime``
    # here, so the import is annotation-only.
    from datetime import datetime

NICKNAME_MAX_LENGTH = 32


class UserState(models.TextChoices):
    """Account state. ``BANNED`` and ``DEACTIVATED`` both stop trading."""

    ACTIVE = "ACTIVE", _("Active")
    BANNED = "BANNED", _("Banned")
    DEACTIVATED = "DEACTIVATED", _("Deactivated")


class User(AbstractUser):
    """Custom user model: email is the only identifier, there is no username.

    If adding fields that need to be filled at user signup, check
    ``forms.SignupForm`` and ``forms.SocialSignupForms`` accordingly.
    """

    # First and last name do not cover name patterns around the globe.
    # ``nickname`` is the single display name; it is blank until the user sets
    # one, and ``display_name`` provides a non-identifying fallback.
    nickname = CharField(
        _("nickname"),
        max_length=NICKNAME_MAX_LENGTH,
        blank=True,
        default="",
    )
    first_name = None  # type: ignore[assignment]
    last_name = None  # type: ignore[assignment]
    email = EmailField(_("email address"), unique=True)
    username = None  # type: ignore[assignment]

    state = CharField(
        _("state"),
        max_length=16,
        choices=UserState.choices,
        default=UserState.ACTIVE,
        db_index=True,
    )
    state_changed_at = models.DateTimeField(
        _("state changed at"),
        null=True,
        blank=True,
    )
    # Operator-supplied reason. Never returned by any user-facing endpoint.
    state_reason = models.TextField(_("state reason"), blank=True, default="")

    USERNAME_FIELD = "email"
    REQUIRED_FIELDS = []

    objects: ClassVar[UserManager] = UserManager()

    class Meta:
        verbose_name = _("user")
        verbose_name_plural = _("users")
        constraints = [
            # Case-insensitive uniqueness of the login identifier.
            UniqueConstraint(Lower("email"), name="uq_users_email_lower"),
        ]

    def __str__(self) -> str:
        return self.email

    def get_absolute_url(self) -> str:
        """Get URL for user's detail view.

        Returns:
            str: URL for user detail.

        """
        return reverse("users:detail", kwargs={"pk": self.id})

    @property
    def display_name(self) -> str:
        """Public name, safe to return to other users.

        Falls back to the part of the email before ``@`` when no nickname is
        set. The full address is deliberately never used: listings are public
        and an email address is not something a seller agreed to publish.
        """
        if self.nickname:
            return self.nickname
        return self.email.partition("@")[0]

    @property
    def is_active_for_trading(self) -> bool:
        """``ACTIVE`` is the only state allowed to trade or send messages."""
        return self.state == UserState.ACTIVE

    def set_state(
        self,
        state: UserState | str,
        *,
        reason: str = "",
        changed_at: datetime | None = None,
    ) -> None:
        """Change the account state, keeping the evidence columns coherent.

        This is the only sanctioned way to move an account between states. The
        ban/unban admin action (O02) is expected to call it inside a
        transaction and record an audit entry; direct writes to ``state`` are
        what make ``state_changed_at`` lie.

        ``changed_at`` uses the application clock, not ``clock_timestamp()``.
        Account state does not participate in the listing/order exclusivity
        rules, so it does not need the database clock (INV-5 is about the
        authoritative clock taken after locking order rows).
        """
        if state == self.state:
            return
        self.state = state
        self.state_reason = reason
        self.state_changed_at = changed_at or timezone.now()
        self.save(update_fields=["state", "state_reason", "state_changed_at"])

        # Emit after the change is durable, so a receiver (the realtime layer)
        # that revokes live connections sees the new state, not the old one.
        from .signals import account_state_changed  # noqa: PLC0415

        account_state_changed.send(sender=self.__class__, user=self, state=state)


class UserBlock(models.Model):
    """One user blocking another (DOMAIN_DESIGN.md section 4.1 / 15.1)."""

    blocker = models.ForeignKey(
        User,
        verbose_name=_("blocker"),
        related_name="blocks_initiated",
        on_delete=models.CASCADE,
    )
    blocked = models.ForeignKey(
        User,
        verbose_name=_("blocked"),
        related_name="blocks_received",
        on_delete=models.CASCADE,
    )
    created_at = models.DateTimeField(_("created at"), auto_now_add=True)

    class Meta:
        verbose_name = _("user block")
        verbose_name_plural = _("user blocks")
        constraints = [
            UniqueConstraint(
                fields=["blocker", "blocked"],
                name="uq_user_blocks_pair",
            ),
            # A block relation must be between two different accounts.
            models.CheckConstraint(
                condition=~Q(blocker=F("blocked")),
                name="ck_user_blocks_not_self",
            ),
        ]

    def __str__(self) -> str:
        return f"{self.blocker_id} -> {self.blocked_id}"
