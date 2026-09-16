"""Settings for the *isolated* end-to-end environment.

This module exists so that a real-browser test run never points at the shared
development database. Everything that makes an environment addressable - the
database, the cache, the mailbox, the upload root - is fixed here to the
dedicated E2E stack (``ops/compose.e2e.yml``), and the file deliberately does
**not** import ``_env_file`` the way ``local`` and ``test`` do: reading
``api/.env`` would pull in the development DSNs, which is the exact mistake this
module is here to prevent.

What it is not
--------------
It is not a mock environment and not a "test" settings module. There is no
in-memory database, no locmem mailbox, no relaxed password hasher, no
``DEBUG = True``. Requests take the same path they take in production: real
PostgreSQL, real Valkey, real SMTP into Mailpit, real allauth flows, real
migrations. The only differences from production are the ones a test
environment cannot avoid:

* hosts and origins are loopback, and CSRF trusts the SPA origin;
* mail goes to Mailpit instead of a real provider (the project never sends real
  mail from a test environment);
* ``ALLOW_E2E_TEST_HELPERS`` is on, which is what lets the run create its own
  operator account and clean up after itself - see ``config/settings/base.py``
  for why that is a settings flag and not an endpoint;
* ``STATIC_ROOT`` is a directory of this environment's own, collected before
  the server starts, so the browser chain gets a styled admin (WhiteNoise
  serves it - see the static-files note in ``config/settings/base.py``).

Ports are the dev stack's neighbours on purpose (55433/56380/51026/58026 and
8001), so both environments can run at once without either one being taken down.
Each is overridable, and ``ops/e2e-backend.sh`` is what sets them consistently.
"""

from __future__ import annotations

from .base import *  # noqa: F403
from .base import HEADLESS_FRONTEND_URLS
from .base import build_headless_frontend_urls
from .base import env

# GENERAL
# ------------------------------------------------------------------------------
# A fixed development-only key. It signs this environment's session cookies and
# nothing else; the value must never be reused for a deployment (production
# reads DJANGO_SECRET_KEY and has no default at all).
SECRET_KEY = env.str(
    "E2E_SECRET_KEY",
    default="e2e-only-not-a-secret-3Qk8v2Lm5Rt9Wx1Yz4Bd7Nf0Hj6Pc2Vs",
)

# Not DEBUG: the E2E run is meant to surface production-shaped behaviour,
# including the project's real error envelope on an unhandled failure. The one
# thing that would have come with DEBUG - a styled admin - is provided instead
# by WhiteNoise and a collected STATIC_ROOT, which is also how production does
# it, so the run exercises that path rather than a development-only substitute.
DEBUG = False

ALLOWED_HOSTS = env.list(
    "E2E_ALLOWED_HOSTS",
    default=["127.0.0.1", "localhost", "testserver"],
)

# TEST-ONLY CAPABILITIES
# ------------------------------------------------------------------------------
# See the block in config/settings/base.py. This is the only module that sets it.
ALLOW_E2E_TEST_HELPERS = True

# DATABASES
# ------------------------------------------------------------------------------
# Read from ``E2E_DATABASE_URL`` and not from ``DATABASE_URL``: the two
# environments' variable names do not overlap, so a shell that already has the
# development DSN exported cannot silently redirect this one at the shared
# database. base.py's default (a local socket, ``campus_market_api``) is
# replaced rather than inherited, and the fallback below names the E2E container
# - the safe direction to fail in is "an empty E2E database", never "the
# development one".
DATABASES = {
    "default": env.db(
        "E2E_DATABASE_URL",
        default=(
            "postgres://campus_e2e:campus_e2e_pw@127.0.0.1:55433/campus_market_e2e"
        ),
    ),
}
DATABASES["default"]["ATOMIC_REQUESTS"] = True

# CACHES
# ------------------------------------------------------------------------------
# The E2E Valkey container, on its own database index. Clearing it cannot reach
# development's (56379).
REDIS_URL = env.str("E2E_REDIS_URL", default="redis://127.0.0.1:56380/0")
REDIS_CACHE_URL = env.str("E2E_REDIS_CACHE_URL", default="redis://127.0.0.1:56380/1")
CACHES["default"]["LOCATION"] = REDIS_CACHE_URL  # noqa: F405
CACHES["default"]["KEY_PREFIX"] = "campus-e2e"  # noqa: F405

# CHANNELS
# ------------------------------------------------------------------------------
# The realtime channel layer lives on the E2E Valkey, on its own database index.
# base.py computes CHANNEL_LAYERS from its own REDIS_URL (the flat redis://
# default), so it must be replaced here rather than inherited - otherwise the
# E2E backend would fan out hints over redis://localhost:6379, not this stack.
CHANNEL_LAYERS = {
    "default": {
        "BACKEND": "channels_redis.core.RedisChannelLayer",
        "CONFIG": {
            "hosts": [REDIS_URL],
            "prefix": "campus-channels-e2e",
        },
    },
}

# CELERY
# ------------------------------------------------------------------------------
# The worker/beat and the on_commit outbox wake talk to the E2E broker. base.py
# derived CELERY_BROKER_URL from its own REDIS_URL, so it is rebased to this
# stack's Valkey (otherwise a worker would try redis://localhost:6379/0).
CELERY_BROKER_URL = REDIS_URL
CELERY_RESULT_BACKEND = REDIS_URL
CELERY_WORKER_HIJACK_ROOT_LOGGER = False

# EMAIL
# ------------------------------------------------------------------------------
# Real SMTP, into the E2E Mailpit (127.0.0.1:51026, UI 58026). Not locmem: the
# browser chain has to follow a link that was actually delivered over SMTP, and
# a test that fakes that would not be testing the flow the user walks.
EMAIL_BACKEND = "django.core.mail.backends.smtp.EmailBackend"
EMAIL_HOST = env.str("E2E_EMAIL_HOST", default="127.0.0.1")
EMAIL_PORT = env.int("E2E_EMAIL_PORT", default=51026)
EMAIL_USE_TLS = False
EMAIL_USE_SSL = False
EMAIL_HOST_USER = ""
EMAIL_HOST_PASSWORD = ""
DEFAULT_FROM_EMAIL = "Campus Market E2E <no-reply@example.invalid>"

# UPLOADS
# ------------------------------------------------------------------------------
# Outside the repository, and outside the dev upload root: a run's files are
# thrown away with the container stack rather than accumulating next to the
# code.
# S108: that separation is the whole point - the path is a scratch directory by
# design, and ``ops/e2e-backend.sh`` owns its lifetime.
UPLOAD_ROOT = env.str(
    "E2E_UPLOAD_ROOT",
    default="/tmp/campus-market-e2e/uploads",  # noqa: S108
)

# STATIC FILES
# ------------------------------------------------------------------------------
# Its own STATIC_ROOT as well, for the same reason as UPLOAD_ROOT: the default
# is ``api/staticfiles``, the one directory the development backend also serves
# from, and collecting into it would put this run's output in the working tree.
# ``ops/e2e-backend.sh start`` runs collectstatic into this path - before the
# server starts, because WhiteNoise indexes STATIC_ROOT when the process boots.
STATIC_ROOT = env.str(
    "E2E_STATIC_ROOT",
    default="/tmp/campus-market-e2e/staticfiles",  # noqa: S108
)

# FRONTEND (SPA) URLS
# ------------------------------------------------------------------------------
# Mail links have to come back to *this* run's front end. The default is the
# E2E SPA port; 5173 is also trusted so a run that reuses the development vite
# server (proxying to the E2E backend) still gets working links and CSRF.
FRONTEND_BASE_URL = env.str(
    "E2E_FRONTEND_BASE_URL",
    default="http://127.0.0.1:5273",
)
HEADLESS_FRONTEND_URLS = HEADLESS_FRONTEND_URLS or build_headless_frontend_urls(
    FRONTEND_BASE_URL,
)
CSRF_TRUSTED_ORIGINS = [
    FRONTEND_BASE_URL,
    "http://127.0.0.1:5173",
    "http://localhost:5173",
    "http://localhost:5273",
]

# Same origins for the WebSocket upgrade (see config/settings/base.py). The E2E
# SPA connects on its own port; 5173 stays trusted for a run that reuses the
# development vite server proxying to this backend.
WS_ALLOWED_ORIGINS = [
    FRONTEND_BASE_URL,
    "http://127.0.0.1:5173",
    "http://localhost:5173",
    "http://localhost:5273",
]

# The SPA is proxied to this server in every environment the project runs in,
# so no CORS allowance is needed; leaving it empty keeps cookies same-origin.
CORS_ALLOWED_ORIGINS = []

# SECURITY
# ------------------------------------------------------------------------------
# Deliberately the plain (non-``__Secure-``) cookie names and no HTTPS
# redirects: this environment is HTTP on loopback. Nothing else is relaxed -
# session and CSRF cookie flags keep their base values.
SECURE_SSL_REDIRECT = False
SESSION_COOKIE_SECURE = False
CSRF_COOKIE_SECURE = False

# LOGGING
# ------------------------------------------------------------------------------
# One line per request would drown the browser run's output; warnings and above
# still print, which is what a failing E2E run needs to see.
LOGGING["root"]["level"] = "WARNING"  # noqa: F405
