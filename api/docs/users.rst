.. _users:

Users
======================================================================

The project has a custom user model (``campus_market_api.users.models.User``),
which is what the generated scaffold was advising here — its original text was
cookiecutter's generic "starting a new project, it's highly recommended to set
up a custom user model", written before this project existed. The model is not
a decision left open: it is in place, and swapping it later would be a
migration, not a settings change.

Account state
-------------

``state``
   A column on the user: ``ACTIVE`` / ``BANNED`` / ``DEACTIVATED``. This one
   does live on the row, so ``IsActiveAccount`` is a field read.

Email verification is **not** a column. It is an ``allauth`` fact, and
``IsVerified`` asks for it directly::

    EmailAddress.objects.filter(user_id=user.pk, verified=True).exists()

The JSON field ``user.email_verified`` that clients see is assembled for the
session response; there is no such model field, and adding one would be a second
source of truth for a fact allauth already owns.

Trading permission
------------------

Trading permission is exactly *verified address* **and** ``state == ACTIVE``,
enforced by ``IsVerifiedActiveUser`` in ``campus_market_api/core/permissions.py``.
The three permission classes there are written out separately rather than
composed with DRF's ``&``, because the client has to be able to tell "confirm
your email first" (``email_not_verified``) apart from "this account is
suspended" (``account_not_active``), and a composed operator loses that.

``IsVerified`` is deliberately **blind to ``is_staff``**. An operator without a
confirmed address is refused on trading endpoints exactly like anybody else, and
confirming costs them nothing. The admin is a separate path and does not need an
exemption to stay reachable: ``manage.py createadmin`` provisions the address
already confirmed, and the admin surface is gated by a TOTP device
(``core.middleware.StaffMFAEnrollmentMiddleware``) rather than by a role-shaped
shortcut through the trading rules.

``core/tests/test_permission_matrix.py`` is the authority on which endpoint
requires what, and it asserts ``inspect.getsource(IsVerified)`` so that a
role-based shortcut cannot be reintroduced quietly.

.. automodule:: campus_market_api.users.models
   :members:
   :noindex:
