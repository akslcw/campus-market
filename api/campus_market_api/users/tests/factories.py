from collections.abc import Sequence
from typing import Any

from allauth.account.models import EmailAddress
from factory import Faker
from factory import Sequence as FactorySequence
from factory import post_generation
from factory.django import DjangoModelFactory

from campus_market_api.users.models import User
from campus_market_api.users.models import UserState


class UserFactory(DjangoModelFactory[User]):
    email = Faker("email")
    nickname = Faker("name")

    @post_generation
    def password(self, create: bool, extracted: Sequence[Any], **kwargs):  # noqa: FBT001
        password = (
            extracted
            if extracted
            else Faker(
                "password",
                length=42,
                special_chars=True,
                digits=True,
                upper_case=True,
                lower_case=True,
            ).evaluate(None, None, extra={"locale": None})
        )
        self.set_password(password)

    @post_generation
    def verified(self, create: bool, extracted: Sequence[Any], **kwargs):  # noqa: FBT001
        """Mark the address confirmed.

        Off by default, because "signed in but unverified" is a state the
        project gates on and tests need to be able to construct it.
        """
        if not create:
            return
        if extracted:
            EmailAddress.objects.update_or_create(
                user=self,
                email=self.email,
                defaults={"verified": True, "primary": True},
            )

    @classmethod
    def _after_postgeneration(cls, instance, create, results=None):
        """Save again the instance if creating and at least one hook ran."""
        if create and results and not cls._meta.skip_postgeneration_save:
            # Some post-generation hooks ran, and may have modified us.
            instance.save()

    class Meta:
        model = User
        django_get_or_create = ["email"]


class StaffUserFactory(UserFactory):
    """An operator.

    Created with an unusable password and no TOTP device unless a test asks
    for one - the same starting state ``manage.py createadmin`` produces.
    """

    email = FactorySequence(lambda n: f"operator{n}@example.com")
    nickname = FactorySequence(lambda n: f"Operator {n}")
    is_staff = True
    is_superuser = False


class BannedUserFactory(UserFactory):
    state = UserState.BANNED
