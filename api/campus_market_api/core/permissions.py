"""Reusable DRF permissions.

The project separates two gates that are easy to conflate:

* **authenticated** - has a session.
* **verified** - has confirmed an email address. Mandatory verification means
  allauth itself blocks sign-in for unverified accounts, but the permission
  still checks the ``EmailAddress`` row rather than assuming the login stage
  ran. A session created by any other route (an operator's, a future SSO
  provider's) must not bypass the trading gate.
* **active** - the account is not banned or deactivated. This is a *re-check at
  the point of use*, not a property of the session: a ban takes effect on the
  next request even though the session cookie is still valid.
"""

from __future__ import annotations

from allauth.account.models import EmailAddress
from rest_framework import permissions

from campus_market_api.users.models import UserState


class IsVerified(permissions.BasePermission):
    """Requires a confirmed email address.

    Deliberately blind to ``is_staff``. Trading eligibility follows from the
    *address* an account confirmed, not from the role it holds: an operator
    without a confirmed address is refused here exactly like anybody else, and
    confirming one costs them nothing - they keep the operator role and reach
    the admin through it.

    The admin is a genuinely separate path and does not need this exemption to
    stay reachable: operators are provisioned by ``manage.py createadmin``,
    which creates the address already confirmed, and the admin surface is
    gated by a TOTP device (``core.middleware.StaffMFAEnrollmentMiddleware``)
    rather than by a role-shaped shortcut through trading rules.

    ``inspect.getsource(IsVerified)`` is asserted in
    ``core/tests/test_permission_matrix.py`` to keep the shortcut from being
    reintroduced - the check has to be on the account, so reading the role
    here would be a bug however it was spelled.
    """

    message = "Verify your email address before doing this."
    code = "email_not_verified"

    def has_permission(self, request, view) -> bool:
        user = request.user
        if not (user and user.is_authenticated):
            return False
        return EmailAddress.objects.filter(user_id=user.pk, verified=True).exists()


class IsActiveAccount(permissions.BasePermission):
    """Requires ``state == ACTIVE``.

    ``BANNED`` and ``DEACTIVATED`` accounts keep their session until it expires;
    every trading and communication entry point has to refuse them explicitly.
    """

    message = "This account is not allowed to do this."
    code = "account_not_active"

    def has_permission(self, request, view) -> bool:
        user = request.user
        if not (user and user.is_authenticated):
            return False
        return user.state == UserState.ACTIVE


class IsVerifiedActiveUser(permissions.BasePermission):
    """Verified *and* active: the gate for publishing and trading.

    Written out rather than composed with DRF's ``&`` so that the denial reason
    stays specific: a client needs to tell "confirm your email" apart from "this
    account is suspended", and DRF's composed operators lose that distinction.

    Reporting the specific reason needs one extra step. DRF reads ``message``
    and ``code`` off the permission *instance* after ``has_permission`` returns
    False, so the two defaults below are overwritten with the failing leg's own
    values. Instance state is safe to use here because DRF instantiates the
    permission classes afresh for every request.
    """

    message = "This action requires a verified, active account."
    code = "account_not_eligible"

    def has_permission(self, request, view) -> bool:
        for leg in (IsVerified(), IsActiveAccount()):
            if not leg.has_permission(request, view):
                self.message = leg.message
                self.code = leg.code
                return False
        return True
