"""
Settings used by pytest.

These are NOT a mock environment: the test suite runs against a real
PostgreSQL server and a real Valkey/Redis server (see compose.dev.yml). Only
things that are genuinely external to correctness are swapped:

* the password hasher is relaxed for speed,
* email is captured in memory instead of being handed to Mailpit. The Mailpit
  path is *not* left untested because of that: ``core/tests/test_mail_transport.py``
  overrides the backend back to SMTP for the few tests that assert real
  delivery, and requires the dev stack to be running.

There is deliberately no SQLite fallback. A database that cannot reproduce
row-level locking or partial unique indexes cannot validate this domain.
"""

from . import _env_file  # noqa: F401  - must precede .base, see its docstring
from .base import *  # noqa: F403
from .base import HEADLESS_FRONTEND_URLS
from .base import TEMPLATES
from .base import build_headless_frontend_urls
from .base import env

# GENERAL
# ------------------------------------------------------------------------------
SECRET_KEY = env(
    "DJANGO_SECRET_KEY",
    default="s1WLoCi6ZqIskR8Pr3uX9QtOVeh7jWs1KuoTQfc7Xl1r1sD5SXscHXfSLasdkSKV",
)
# https://docs.djangoproject.com/en/dev/ref/settings/#test-runner
TEST_RUNNER = "django.test.runner.DiscoverRunner"

# PASSWORDS
# ------------------------------------------------------------------------------
# https://docs.djangoproject.com/en/dev/ref/settings/#password-hashers
PASSWORD_HASHERS = ["django.contrib.auth.hashers.MD5PasswordHasher"]

# EMAIL
# ------------------------------------------------------------------------------
# https://docs.djangoproject.com/en/dev/ref/settings/#email-backend
EMAIL_BACKEND = "django.core.mail.backends.locmem.EmailBackend"

# DEBUGGING FOR TEMPLATES
# ------------------------------------------------------------------------------
TEMPLATES[0]["OPTIONS"]["debug"] = True  # type: ignore[index]

# MEDIA
# ------------------------------------------------------------------------------
# https://docs.djangoproject.com/en/dev/ref/settings/#media-url
MEDIA_URL = "http://media.testserver/"

# CACHES
# ------------------------------------------------------------------------------
# A real Valkey/Redis server, on a database index reserved for tests so that a
# test run can never flush the development cache. conftest.py clears it around
# every test.
#
# allauth keeps rate-limit counters and TOTP replay markers here, so an
# in-memory cache would not exercise the same code paths as deployment.
REDIS_CACHE_URL = env("TEST_REDIS_CACHE_URL", default="redis://127.0.0.1:56379/9")

# CHANNELS
# ------------------------------------------------------------------------------
# The channel layer also runs on the real Valkey, on its own test database index
# so that flushing it never touches the development channel layer. conftest.py
# flushes it around every test.
CHANNEL_LAYERS = {
    "default": {
        "BACKEND": "channels_redis.core.RedisChannelLayer",
        "CONFIG": {
            "hosts": [env("TEST_REDIS_URL", default="redis://127.0.0.1:56379/12")],
            "prefix": "campus-channels-test",
        },
    },
}

# WebSocket origins accepted in tests. The consumer tests override this as
# needed via ``override_settings``; this default is the loopback test origin.
WS_ALLOWED_ORIGINS = ["http://testserver"]

# UPLOADS
# ------------------------------------------------------------------------------
# conftest.py points this at a per-session temporary directory; this value only
# applies if a test somehow runs outside the pytest fixtures.
# S108: a temporary directory is the requirement here, not a shortcut - the
# upload tests assert on files that really land on disk, and those files must
# not touch the development upload root.
UPLOAD_ROOT = env("TEST_UPLOAD_ROOT", default="/tmp/campus-market-test-uploads")  # noqa: S108

# FRONTEND (SPA) URLS
# ------------------------------------------------------------------------------
# Set to the development SPA so the regression tests exercise the *real* mail
# link mapping rather than only a hand-written dictionary: if the derivation in
# base.py breaks, these tests fail instead of a developer finding out from a
# mail that opens the wrong page.
#
# Rebuilt here for the same reason local.py rebuilds it - base.py computed it
# from the empty production default, before this value existed.
FRONTEND_BASE_URL = env.str("TEST_FRONTEND_BASE_URL", default="http://127.0.0.1:5173")
HEADLESS_FRONTEND_URLS = HEADLESS_FRONTEND_URLS or build_headless_frontend_urls(
    FRONTEND_BASE_URL,
)

# Your stuff...
# ------------------------------------------------------------------------------
