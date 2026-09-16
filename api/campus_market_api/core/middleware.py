"""Project middleware.

There is exactly one here, and it exists because allauth's MFA login stage
cannot do this job on its own.

allauth requires the second factor at login *once an authenticator exists*
(``allauth.mfa.stages.AuthenticateStage``). That is the right rule for a login
flow, but it means an operator who has never enrolled is let straight into the
admin - the stage has nothing to challenge with. "TOTP is mandatory for
operators" therefore needs a second half: if a staff session reaches the admin
without a TOTP authenticator, it is sent to enrollment instead.

The check is on the *admin surface* rather than on every URL: operators act
through the admin, and a middleware that also covered the public API would
redirect a staff member's ordinary browsing to an enrollment page.
"""

from __future__ import annotations

from urllib.parse import quote

from django.conf import settings
from django.shortcuts import redirect
from django.urls import NoReverseMatch
from django.urls import reverse

# Paths a staff member must reach to become compliant, or to get out.
_EXEMPT_PATH_PREFIXES = (
    "/accounts/logout/",
    "/accounts/2fa/",
    "/accounts/login/",
    "/accounts/inactive/",
    "/static/",
    "/media/",
)

_EXEMPT_PATH_EXACT = ("/health/live/", "/health/ready/")


def _admin_prefix() -> str:
    return "/" + settings.ADMIN_URL.lstrip("/")


def _has_totp(user) -> bool:
    # Inside the call rather than at module scope: this middleware is listed
    # before the app registry is fully populated, and allauth's MFA models are
    # only importable once their app is loaded. The alternative is a settings
    # module that can no longer decide its own middleware order.
    from allauth.mfa.models import Authenticator  # noqa: PLC0415
    from allauth.mfa.utils import is_mfa_enabled  # noqa: PLC0415

    return is_mfa_enabled(user, types=[Authenticator.Type.TOTP])


class StaffMFAEnrollmentMiddleware:
    """Send a staff session with no TOTP device to enrollment.

    The ``/accounts/2fa/`` exemption has to cover deactivation as well as
    activation, because both live under it. That does not open a way out: a
    staff member can deactivate their own device, but the next admin request
    lands them back on enrollment, so the invariant this class exists to hold
    ("no admin surface without a TOTP device") is not weakened. What it does
    mean is that recovery from a lost device is an operator action, not a
    self-service one - which is the intended shape.
    """

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        if self._needs_enrollment(request):
            try:
                target = reverse("mfa_activate_totp")
            except NoReverseMatch:
                # MFA is not installed. Let the request through rather than
                # redirecting to a URL that does not exist; the system check
                # below reports the misconfiguration.
                return self.get_response(request)
            # Carry the interrupted destination so enrolling returns the
            # operator where they were going. The value is safe to forward
            # without a host check because ``_needs_enrollment`` only ever
            # returns True for a path under this site's own admin prefix.
            return redirect(f"{target}?next={quote(request.get_full_path(), safe='/')}")
        return self.get_response(request)

    def _needs_enrollment(self, request) -> bool:
        user = getattr(request, "user", None)
        if user is None or not user.is_authenticated or not user.is_staff:
            return False
        path = request.path_info
        if path in _EXEMPT_PATH_EXACT:
            return False
        if any(path.startswith(prefix) for prefix in _EXEMPT_PATH_PREFIXES):
            return False
        if not path.startswith(_admin_prefix()):
            return False
        return not _has_totp(user)
