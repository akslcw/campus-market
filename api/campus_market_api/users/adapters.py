from __future__ import annotations

import typing

from allauth.account.adapter import DefaultAccountAdapter
from allauth.socialaccount.adapter import DefaultSocialAccountAdapter
from django.conf import settings

if typing.TYPE_CHECKING:
    from allauth.socialaccount.models import SocialLogin
    from django.http import HttpRequest

    from campus_market_api.users.models import User


class AccountAdapter(DefaultAccountAdapter):
    def is_open_for_signup(self, request: HttpRequest) -> bool:
        return getattr(settings, "ACCOUNT_ALLOW_REGISTRATION", True)

    def clean_email(self, email: str) -> str:
        """Normalise the address to lower case.

        The login identifier is compared case-insensitively (see the
        ``uq_users_email_lower`` constraint on the user model), so the stored
        value must be normalised too. Without this, signing up as ``A@x.com``
        while ``a@x.com`` exists would pass allauth's own checks and then fail
        at the database level with an IntegrityError, which is a 500 rather
        than a field error the user can act on.

        The local part of an address is technically case-sensitive per RFC
        5321, but no consumer mail provider an ordinary user can reach treats
        it that way, and treating ``A@x.com`` as a second account would be a
        far worse outcome than normalising it.
        """
        return super().clean_email(email).strip().lower()


class SocialAccountAdapter(DefaultSocialAccountAdapter):
    def is_open_for_signup(
        self,
        request: HttpRequest,
        sociallogin: SocialLogin,
    ) -> bool:
        return getattr(settings, "ACCOUNT_ALLOW_REGISTRATION", True)

    def populate_user(
        self,
        request: HttpRequest,
        sociallogin: SocialLogin,
        data: dict[str, typing.Any],
    ) -> User:
        """
        Populates user information from social provider info.

        See: https://docs.allauth.org/en/latest/socialaccount/advanced.html#creating-and-populating-user-instances
        """
        user = super().populate_user(request, sociallogin, data)
        if not user.nickname:
            if name := data.get("name"):
                user.nickname = name
            elif first_name := data.get("first_name"):
                user.nickname = first_name
                if last_name := data.get("last_name"):
                    user.nickname += f" {last_name}"
        return user
