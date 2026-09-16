from __future__ import annotations

from django.contrib.auth.signals import user_logged_out
from django.dispatch import receiver

from campus_market_api.users.signals import account_state_changed

from .consumers import revoke_user_channels


@receiver(user_logged_out)
def _revoke_on_logout(sender, user, **kwargs) -> None:
    """A signed-out account's live connections must stop receiving pushes."""
    if user is not None:
        revoke_user_channels(user.pk)


@receiver(account_state_changed)
def _revoke_on_state_change(sender, user, state, **kwargs) -> None:
    """Banning/deactivating an account revokes its connections (裁决 6)."""
    if state in {"BANNED", "DEACTIVATED"}:
        revoke_user_channels(user.pk)
