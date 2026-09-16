from allauth.account.decorators import secure_admin_login
from django.conf import settings
from django.contrib import admin
from django.contrib.auth import admin as auth_admin
from django.utils.translation import gettext_lazy as _
from unfold.admin import ModelAdmin

from .forms import UserAdminChangeForm
from .forms import UserAdminCreationForm
from .models import User
from .models import UserBlock

if settings.DJANGO_ADMIN_FORCE_ALLAUTH:
    # Force the `admin` sign in process to go through the `django-allauth` workflow:
    # https://docs.allauth.org/en/latest/common/admin.html#admin
    # This is what puts the mandatory TOTP step in front of the admin: the
    # allauth login stage runs for staff accounts that hold an authenticator.
    admin.autodiscover()
    admin.site.login = secure_admin_login(admin.site.login)  # type: ignore[method-assign]


@admin.register(User)
class UserAdmin(auth_admin.UserAdmin, ModelAdmin):
    form = UserAdminChangeForm
    add_form = UserAdminCreationForm
    fieldsets = (
        (None, {"fields": ("email", "password")}),
        (_("Personal info"), {"fields": ("nickname",)}),
        (
            _("Permissions"),
            {
                "fields": (
                    "is_active",
                    "is_staff",
                    "is_superuser",
                    "groups",
                    "user_permissions",
                ),
            },
        ),
        (_("Important dates"), {"fields": ("last_login", "date_joined")}),
        (
            # Read-only on purpose. Editing these here would be a back-office
            # bypass of the ban flow: the state change has to go through the
            # domain service so that evidence and side effects stay coherent
            # (DOMAIN_DESIGN.md section 6.6, F06 "no back-office bypass").
            # O02 adds an audited action that calls it.
            _("Account state (read only)"),
            {
                "fields": ("state", "state_changed_at", "state_reason"),
                "description": _(
                    "Changed only through the account-state flow, not from this form.",
                ),
            },
        ),
    )
    readonly_fields = ["state", "state_changed_at", "state_reason"]
    list_display = ["email", "nickname", "state", "is_superuser", "is_active"]
    list_filter = ["state", "is_superuser", "is_staff", "is_active"]
    search_fields = ["email", "nickname"]
    ordering = ["id"]
    add_fieldsets = (
        (
            None,
            {
                "classes": ("wide",),
                "fields": ("email", "password1", "password2"),
            },
        ),
    )


@admin.register(UserBlock)
class UserBlockAdmin(ModelAdmin):
    list_display = ["blocker", "blocked", "created_at"]
    list_filter = ["created_at"]
    search_fields = ["blocker__email", "blocked__email"]
    # Blocks are created and removed by the users involved, not by operators.
    # The relation is registered here for support and audit purposes only.
    readonly_fields = ["blocker", "blocked", "created_at"]

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False
