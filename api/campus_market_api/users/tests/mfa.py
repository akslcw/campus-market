"""TOTP helpers for tests.

Operators must carry a TOTP authenticator before the admin is reachable (see
``core.middleware.StaffMFAEnrollmentMiddleware``), so every test that logs in
as an operator needs one. Building it through allauth's own
``TOTP.activate`` is deliberate: a hand-built ``Authenticator`` row would test
the middleware against a shape allauth never produces, and would not exercise
the encrypted payload at all.
"""

from __future__ import annotations

import time

from allauth.mfa import app_settings as mfa_settings
from allauth.mfa.totp.internal.auth import TOTP
from allauth.mfa.totp.internal.auth import generate_totp_secret
from allauth.mfa.totp.internal.auth import hotp_value


def activate_totp(user, secret: str) -> str:
    """Attach ``secret`` as ``user``'s TOTP authenticator and return it.

    Separate from ``enable_totp`` for the tests that need two accounts to hold
    the *same* secret - the shape a shared device has, and the only way to ask
    whether allauth's per-user state really is per user rather than per code.
    """
    TOTP.activate(user, secret)
    user.refresh_from_db()
    return secret


def enable_totp(user) -> str:
    """Attach a TOTP authenticator to ``user`` and return its shared secret."""
    return activate_totp(user, generate_totp_secret())


def current_code(secret: str, *, offset: int = 0) -> str:
    """A valid code for ``secret`` right now (or ``offset`` periods away).

    The replay protection in ``TOTP._mark_code_used`` keeps a used code out of
    the cache for one period, so a test that needs a *fresh* code after a
    successful login asks for the next period rather than reusing the current
    one.
    """
    counter = int(time.time()) // mfa_settings.TOTP_PERIOD + offset
    return f"{hotp_value(secret, counter):06d}"
