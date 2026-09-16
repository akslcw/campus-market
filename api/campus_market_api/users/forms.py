from allauth.account.forms import SignupForm
from allauth.socialaccount.forms import SignupForm as SocialSignupForm
from django.contrib.auth import forms as admin_forms
from django.core.exceptions import ValidationError
from django.forms import EmailField
from django.utils.translation import gettext_lazy as _

from .models import User

DUPLICATE_EMAIL_MESSAGE = _("This email has already been taken.")


class _UniqueEmailFormMixin:
    """Report a duplicate address exactly once, and case-insensitively.

    An email-only user model has two independent guards on the address, and
    without this they both report on the same submission:

    * the ``unique=True`` field validator, which emits the friendly message
      above but compares **case-sensitively** - so it stays silent for
      ``A@x.com`` when ``a@x.com`` exists; and
    * the model's ``UniqueConstraint(Lower("email"))``, which is
      case-insensitive but surfaces as the raw form-level
      ``Constraint "uq_users_email_lower" is violated.``, a database
      identifier an operator cannot act on.

    The complaint lands twice because of ordering: ``_post_clean`` checks
    ``Meta.constraints`` before ``validate_unique`` has reported the field
    error, and ``_get_validation_exclusions`` was computed before either error
    existed, so ``email`` is not yet excluded from the constraint check.

    Raising here fixes both at once. ``clean_email`` runs during
    ``_clean_fields``, so ``email`` is already in ``form._errors`` by the time
    ``_post_clean`` computes its exclusions; Django then skips both the
    constraint and the (case-sensitive) unique check for that field, and the
    single message the operator sees is this one.
    """

    def clean_email(self):
        email = self.cleaned_data["email"]
        clashes = User.objects.filter(email__iexact=email)
        if self.instance.pk:
            # Editing an account without changing its address is not a clash.
            clashes = clashes.exclude(pk=self.instance.pk)
        if clashes.exists():
            raise ValidationError(DUPLICATE_EMAIL_MESSAGE)
        return email


class UserAdminChangeForm(_UniqueEmailFormMixin, admin_forms.UserChangeForm):
    class Meta(admin_forms.UserChangeForm.Meta):  # type: ignore[name-defined]
        model = User
        field_classes = {"email": EmailField}


class UserAdminCreationForm(_UniqueEmailFormMixin, admin_forms.AdminUserCreationForm):
    """
    Form for User Creation in the Admin Area.
    To change user signup, see UserSignupForm and UserSocialSignupForm.
    """

    class Meta(admin_forms.UserCreationForm.Meta):  # type: ignore[name-defined]
        model = User
        fields = ("email",)
        field_classes = {"email": EmailField}
        error_messages = {
            "email": {"unique": DUPLICATE_EMAIL_MESSAGE},
        }


class UserSignupForm(SignupForm):
    """
    Form that will be rendered on a user sign up section/screen.
    Default fields will be added automatically.
    Check UserSocialSignupForm for accounts created from social.
    """


class UserSocialSignupForm(SocialSignupForm):
    """
    Renders the form when user has signed up using social accounts.
    Default fields will be added automatically.
    See UserSignupForm otherwise.
    """
