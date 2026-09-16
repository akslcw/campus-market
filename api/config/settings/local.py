from . import _env_file  # noqa: F401  - must precede .base, see its docstring
from .base import *  # noqa: F403
from .base import CSRF_TRUSTED_ORIGINS
from .base import HEADLESS_FRONTEND_URLS
from .base import INSTALLED_APPS
from .base import MIDDLEWARE
from .base import build_headless_frontend_urls
from .base import env

# GENERAL
# ------------------------------------------------------------------------------
# https://docs.djangoproject.com/en/dev/ref/settings/#debug
DEBUG = True
# https://docs.djangoproject.com/en/dev/ref/settings/#secret-key
SECRET_KEY = env(
    "DJANGO_SECRET_KEY",
    default="2NZQSiOKejMKXku0oLWO8HxdmH0YJ0Rb5pWjHhlvVv4pRBd1IkWMszDHlkxOMwLC",
)
# https://docs.djangoproject.com/en/dev/ref/settings/#allowed-hosts
# S104: this is ``ALLOWED_HOSTS``, not a bind address - the local development
# server still listens on 127.0.0.1 (see docs/ and ops/dev-services.sh). The
# entry is here because the address a container or a phone on the same network
# reaches this machine by is not knowable in advance, and Django refuses the
# request outright if the Host header is not listed.
ALLOWED_HOSTS = env.list(
    "DJANGO_ALLOWED_HOSTS",
    default=["localhost", "127.0.0.1", "0.0.0.0"],  # noqa: S104
)

# EMAIL
# ------------------------------------------------------------------------------
# Host and port come from base (they are ordinary environment settings); the
# local default is the Mailpit container from ../compose.dev.yml.
# Development mail is captured by Mailpit and never leaves the machine.

# THE SPA DURING JOINT DEBUGGING
# ------------------------------------------------------------------------------
# Vite dev server from web/ (`npm run dev`), which proxies /_allauth and /api
# to this backend. Literal 127.0.0.1 rather than `localhost` on purpose: vite
# binds 127.0.0.1, and this machine's /etc/hosts maps `localhost` to both
# 127.0.0.1 and ::1, so a browser that picks the IPv6 address reaches nothing.
# A mail link that does not open is a confusing way to discover that.
FRONTEND_BASE_URL = env.str("FRONTEND_BASE_URL", default="http://127.0.0.1:5173")
# Rebuilt here, not just in base: base computed it from the empty production
# default. An explicit HEADLESS_FRONTEND_URLS from the environment still wins.
HEADLESS_FRONTEND_URLS = HEADLESS_FRONTEND_URLS or build_headless_frontend_urls(
    FRONTEND_BASE_URL,
)

# The browser talks to vite (5173), never to this server directly, and vite's
# `changeOrigin` rewrites Host to 127.0.0.1:8000 - so Django sees a POST whose
# Origin (`http://127.0.0.1:5173`) does not match its own host, and rejects it
# with "CSRF verification failed" unless the frontend origin is trusted here.
# Both spellings are listed so that hand-typing localhost:5173 also works.
#
# This is a development-only allowance: production serves the SPA and the API
# from one origin and needs neither entry.
CSRF_TRUSTED_ORIGINS = [
    *CSRF_TRUSTED_ORIGINS,
    "http://127.0.0.1:5173",
    "http://localhost:5173",
]

# The WebSocket upgrade carries the browser's Origin (the Vite dev origin),
# which is the same origin CSRF trusts above. Strict Origin checking rejects
# an upgrade from anywhere else; keep both spellings so hand-typing localhost
# still works.
WS_ALLOWED_ORIGINS = [
    "http://127.0.0.1:5173",
    "http://localhost:5173",
]

# WhiteNoise
# ------------------------------------------------------------------------------
# NOTE: `whitenoise.runserver_nostatic` is deliberately NOT prepended here.
# The `runserver` command that must win is daphne's ASGI one (daphne is the
# first entry in INSTALLED_APPS); Django resolves management commands in
# INSTALLED_APPS order and the first match wins, so prepending WhiteNoise's
# command would silently downgrade the dev server back to WSGI.
# Static files are covered by WhiteNoise's middleware plus
# `staticfiles_urlpatterns()` in config/urls.py while DEBUG is on.

# django-debug-toolbar
# ------------------------------------------------------------------------------
# https://django-debug-toolbar.readthedocs.io/en/latest/installation.html#prerequisites
INSTALLED_APPS += ["debug_toolbar"]
# https://django-debug-toolbar.readthedocs.io/en/latest/installation.html#middleware
MIDDLEWARE += ["debug_toolbar.middleware.DebugToolbarMiddleware"]
# https://django-debug-toolbar.readthedocs.io/en/latest/configuration.html#debug-toolbar-config
DEBUG_TOOLBAR_CONFIG = {
    "DISABLE_PANELS": [
        "debug_toolbar.panels.redirects.RedirectsPanel",
        # Disable profiling panel due to an issue with Python 3.12+:
        # https://github.com/jazzband/django-debug-toolbar/issues/1875
        "debug_toolbar.panels.profiling.ProfilingPanel",
    ],
    "SHOW_TEMPLATE_CONTEXT": True,
}
# https://django-debug-toolbar.readthedocs.io/en/latest/installation.html#internal-ips
INTERNAL_IPS = ["127.0.0.1", "10.0.2.2"]


# django-extensions
# ------------------------------------------------------------------------------
# https://django-extensions.readthedocs.io/en/latest/installation_instructions.html#configuration
INSTALLED_APPS += ["django_extensions"]

# Celery
# ------------------------------------------------------------------------------
# Inline execution by default, so a developer does not need a worker for
# ordinary work. It is env-switchable precisely so the real broker round trip
# can be exercised without editing this file:
#   CELERY_TASK_ALWAYS_EAGER=False uv run celery -A config.celery_app worker
CELERY_TASK_ALWAYS_EAGER = env.bool("CELERY_TASK_ALWAYS_EAGER", default=True)
# https://docs.celeryq.dev/en/stable/userguide/configuration.html#task-eager-propagates
CELERY_TASK_EAGER_PROPAGATES = True

# Your stuff...
# ------------------------------------------------------------------------------
