"""The two admin account forms, and their handling of a duplicate address."""

import pytest

from campus_market_api.users.forms import DUPLICATE_EMAIL_MESSAGE
from campus_market_api.users.forms import UserAdminChangeForm
from campus_market_api.users.forms import UserAdminCreationForm
from campus_market_api.users.models import User

pytestmark = pytest.mark.django_db


def _creation_form(**overrides) -> UserAdminCreationForm:
    data = {
        "email": "new@example.com",
        "password1": "a-long-enough-passphrase-1",
        "password2": "a-long-enough-passphrase-1",
    }
    data.update(overrides)
    return UserAdminCreationForm(data)


class TestUserAdminCreationForm:
    """The creation form must report a duplicate address exactly once."""

    def test_duplicate_email_is_reported_once_with_the_friendly_message(self, user):
        form = _creation_form(email=user.email)

        assert not form.is_valid()
        # Exactly one error, and it is the actionable one. The model's
        # UniqueConstraint(Lower("email")) must not *also* surface, because all
        # it can say is the raw identifier 'uq_users_email_lower'.
        assert list(form.errors) == ["email"]
        assert form.errors["email"][0] == DUPLICATE_EMAIL_MESSAGE
        assert "uq_users_email_lower" not in str(form.errors)

    def test_duplicate_is_caught_regardless_of_case(self, user):
        # The field's own unique validator compares case-sensitively, so it
        # misses this entirely; the case-insensitive check in clean_email is
        # what catches it. Without it the operator would see only the raw
        # constraint name for the most likely collision of all.
        form = _creation_form(email=user.email.upper())

        assert not form.is_valid()
        assert list(form.errors) == ["email"]
        assert form.errors["email"][0] == DUPLICATE_EMAIL_MESSAGE

    def test_a_new_address_is_accepted(self):
        form = _creation_form(email="fresh@example.com")
        # Password validators and the rest of the form still have to pass, so
        # this is the check that clean_email does not reject everything.
        assert "email" not in form.errors


class TestUserAdminChangeForm:
    def test_saving_a_user_without_changing_its_address_is_not_a_clash(self, user):
        form = UserAdminChangeForm({"email": user.email}, instance=user)
        form.is_valid()
        assert "email" not in form.errors

    def test_taking_another_users_address_is_refused(self, user):
        other = User.objects.create_user(email="taken@example.com")
        form = UserAdminChangeForm({"email": other.email.upper()}, instance=user)
        form.is_valid()

        # Asserted on the email entry rather than the whole error dict: posting a
        # bare dict omits date_joined/state, which the admin's fieldset would
        # always supply, and those errors are irrelevant here.
        assert form.errors["email"][0] == DUPLICATE_EMAIL_MESSAGE
        assert "uq_users_email_lower" not in str(form.errors)

    def test_changing_case_only_is_allowed(self, user):
        """An account may re-case its own address; nobody else holds it."""
        form = UserAdminChangeForm({"email": user.email.upper()}, instance=user)
        form.is_valid()
        assert "email" not in form.errors
