# ERA001 and E501 are off for this file, and only this file.
#
# ERA001 fires on the commented-out ``LANGUAGES`` block below (lines 32-37).
# That is not dead code: it sits under the Django documentation URL for the
# setting and is this file's record of an option the project deliberately does
# not enable. Base settings in this tree document themselves that way, and
# deleting the block would delete the record - "we looked at this and left it
# off" would become indistinguishable from "we never considered it".
#
# E501 fires on three lines (149, 380, 574) that are single unbreakable
# literals: a dotted validator path, the ``verbose`` logging format string, and
# a documentation URL in a comment. Splitting the first two changes the value
# they exist to carry; splitting a URL breaks it. Note this is the opposite
# trade from the ignores in ``pyproject.toml``: those are rules the tree should
# not be held to at all, while this is one file whose subject matter is long
# strings.
# ruff: noqa: ERA001, E501
"""Base settings to build other settings files upon."""

import ssl
from pathlib import Path

import environ

BASE_DIR = Path(__file__).resolve(strict=True).parent.parent.parent
# campus_market_api/
APPS_DIR = BASE_DIR / "campus_market_api"
env = environ.Env()

READ_DOT_ENV_FILE = env.bool("DJANGO_READ_DOT_ENV_FILE", default=False)
if READ_DOT_ENV_FILE:
    # OS environment variables take precedence over variables from .env
    env.read_env(str(BASE_DIR / ".env"))

# GENERAL
# ------------------------------------------------------------------------------
# https://docs.djangoproject.com/en/dev/ref/settings/#debug
DEBUG = env.bool("DJANGO_DEBUG", False)
# Local time zone. Choices are
# http://en.wikipedia.org/wiki/List_of_tz_zones_by_name
# though not all of them may be available with every OS.
# In Windows, this must be set to your system time zone.
TIME_ZONE = "UTC"
# https://docs.djangoproject.com/en/dev/ref/settings/#language-code
LANGUAGE_CODE = "en-us"
# https://docs.djangoproject.com/en/dev/ref/settings/#languages
# from django.utils.translation import gettext_lazy as _
# LANGUAGES = [
#     ('en', _('English')),
#     ('fr-fr', _('French')),
#     ('pt-br', _('Portuguese')),
# ]
# https://docs.djangoproject.com/en/dev/ref/settings/#site-id
SITE_ID = 1
# https://docs.djangoproject.com/en/dev/ref/settings/#use-i18n
USE_I18N = True
# https://docs.djangoproject.com/en/dev/ref/settings/#use-tz
USE_TZ = True
# https://docs.djangoproject.com/en/dev/ref/settings/#locale-paths
LOCALE_PATHS = [str(BASE_DIR / "locale")]

# DATABASES
# ------------------------------------------------------------------------------
# https://docs.djangoproject.com/en/dev/ref/settings/#databases

DATABASES = {
    "default": env.db(
        "DATABASE_URL",
        default="postgres:///campus_market_api",
    ),
}
DATABASES["default"]["ATOMIC_REQUESTS"] = True
# https://docs.djangoproject.com/en/stable/ref/settings/#std:setting-DEFAULT_AUTO_FIELD
DEFAULT_AUTO_FIELD = "django.db.models.BigAutoField"

# URLS
# ------------------------------------------------------------------------------
# https://docs.djangoproject.com/en/dev/ref/settings/#root-urlconf
ROOT_URLCONF = "config.urls"
# https://docs.djangoproject.com/en/dev/ref/settings/#wsgi-application
WSGI_APPLICATION = "config.wsgi.application"
# https://docs.djangoproject.com/en/dev/ref/settings/#asgi-application
# daphne serves this application; see api/config/asgi.py.
ASGI_APPLICATION = "config.asgi.application"

# APPS
# ------------------------------------------------------------------------------
DJANGO_APPS = [
    # daphne must come first: it replaces the ``runserver`` management command
    # with an ASGI one and hooks the ASGI application into the dev server.
    # It is also the single ASGI server this project ships (P02 decision:
    # gunicorn/uvicorn/uvicorn-worker are deliberately not dependencies).
    "daphne",
    "django.contrib.auth",
    "django.contrib.contenttypes",
    "django.contrib.sessions",
    "django.contrib.sites",
    "django.contrib.messages",
    "django.contrib.staticfiles",
    "django.contrib.humanize",
    "django.forms",
]
THIRD_PARTY_APPS = [
    # django-unfold must precede django.contrib.admin so its admin templates
    # take precedence (https://unfoldadmin.com/docs/installation/).
    "unfold",
    "unfold.contrib.filters",
    "unfold.contrib.forms",
    "unfold.contrib.inlines",
    "django.contrib.admin",
    "crispy_forms",
    "crispy_bootstrap5",
    "allauth",
    "allauth.account",
    "allauth.headless",
    "allauth.mfa",
    "allauth.socialaccount",
    "django_celery_beat",
    "rest_framework",
    "django_filters",
    "corsheaders",
    "drf_spectacular",
    "channels",
]

LOCAL_APPS = [
    "campus_market_api.core",
    "campus_market_api.users",
    "campus_market_api.uploads",
    "campus_market_api.listings",
    "campus_market_api.messaging",
]
# https://docs.djangoproject.com/en/dev/ref/settings/#installed-apps
INSTALLED_APPS = DJANGO_APPS + THIRD_PARTY_APPS + LOCAL_APPS

# MIGRATIONS
# ------------------------------------------------------------------------------
# https://docs.djangoproject.com/en/dev/ref/settings/#migration-modules
MIGRATION_MODULES = {"sites": "campus_market_api.contrib.sites.migrations"}

# AUTHENTICATION
# ------------------------------------------------------------------------------
# https://docs.djangoproject.com/en/dev/ref/settings/#authentication-backends
AUTHENTICATION_BACKENDS = [
    "django.contrib.auth.backends.ModelBackend",
    "allauth.account.auth_backends.AuthenticationBackend",
]
# https://docs.djangoproject.com/en/dev/ref/settings/#auth-user-model
AUTH_USER_MODEL = "users.User"
# https://docs.djangoproject.com/en/dev/ref/settings/#login-redirect-url
LOGIN_REDIRECT_URL = "users:redirect"
# https://docs.djangoproject.com/en/dev/ref/settings/#login-url
LOGIN_URL = "account_login"

# PASSWORDS
# ------------------------------------------------------------------------------
# https://docs.djangoproject.com/en/dev/ref/settings/#password-hashers
PASSWORD_HASHERS = [
    # https://docs.djangoproject.com/en/dev/topics/auth/passwords/#using-argon2-with-django
    "django.contrib.auth.hashers.Argon2PasswordHasher",
    "django.contrib.auth.hashers.PBKDF2PasswordHasher",
    "django.contrib.auth.hashers.PBKDF2SHA1PasswordHasher",
    "django.contrib.auth.hashers.BCryptSHA256PasswordHasher",
]
# https://docs.djangoproject.com/en/dev/ref/settings/#auth-password-validators
AUTH_PASSWORD_VALIDATORS = [
    {
        "NAME": "django.contrib.auth.password_validation.UserAttributeSimilarityValidator",
    },
    {"NAME": "django.contrib.auth.password_validation.MinimumLengthValidator"},
    {"NAME": "django.contrib.auth.password_validation.CommonPasswordValidator"},
    {"NAME": "django.contrib.auth.password_validation.NumericPasswordValidator"},
]

# MIDDLEWARE
# ------------------------------------------------------------------------------
# https://docs.djangoproject.com/en/dev/ref/settings/#middleware
MIDDLEWARE = [
    "django.middleware.security.SecurityMiddleware",
    "corsheaders.middleware.CorsMiddleware",
    "whitenoise.middleware.WhiteNoiseMiddleware",
    "django.contrib.sessions.middleware.SessionMiddleware",
    "django.middleware.locale.LocaleMiddleware",
    "django.middleware.common.CommonMiddleware",
    "django.middleware.csrf.CsrfViewMiddleware",
    "django.contrib.auth.middleware.AuthenticationMiddleware",
    "django.contrib.messages.middleware.MessageMiddleware",
    "django.middleware.clickjacking.XFrameOptionsMiddleware",
    "allauth.account.middleware.AccountMiddleware",
    # Must come after AuthenticationMiddleware (it reads request.user) and
    # after MessageMiddleware so a redirect can carry a message. See the module
    # docstring: allauth's MFA login stage only challenges a user who already
    # has an authenticator, so "TOTP is mandatory" needs this second half.
    "campus_market_api.core.middleware.StaffMFAEnrollmentMiddleware",
]

# STATIC
# ------------------------------------------------------------------------------
# https://docs.djangoproject.com/en/dev/ref/settings/#static-root
STATIC_ROOT = str(BASE_DIR / "staticfiles")
# https://docs.djangoproject.com/en/dev/ref/settings/#static-url
STATIC_URL = "/static/"
# https://docs.djangoproject.com/en/dev/ref/contrib/staticfiles/#std:setting-STATICFILES_DIRS
STATICFILES_DIRS = [str(APPS_DIR / "static")]
# https://docs.djangoproject.com/en/dev/ref/contrib/staticfiles/#staticfiles-finders
STATICFILES_FINDERS = [
    "django.contrib.staticfiles.finders.FileSystemFinder",
    "django.contrib.staticfiles.finders.AppDirectoriesFinder",
]

# MEDIA
# ------------------------------------------------------------------------------
# https://docs.djangoproject.com/en/dev/ref/settings/#media-root
MEDIA_ROOT = str(APPS_DIR / "media")
# https://docs.djangoproject.com/en/dev/ref/settings/#media-url
MEDIA_URL = "/media/"

# TEMPLATES
# ------------------------------------------------------------------------------
# https://docs.djangoproject.com/en/dev/ref/settings/#templates
TEMPLATES = [
    {
        # https://docs.djangoproject.com/en/dev/ref/settings/#std:setting-TEMPLATES-BACKEND
        "BACKEND": "django.template.backends.django.DjangoTemplates",
        # https://docs.djangoproject.com/en/dev/ref/settings/#dirs
        "DIRS": [str(APPS_DIR / "templates")],
        # https://docs.djangoproject.com/en/dev/ref/settings/#app-dirs
        "APP_DIRS": True,
        "OPTIONS": {
            # https://docs.djangoproject.com/en/dev/ref/settings/#template-context-processors
            "context_processors": [
                "django.template.context_processors.debug",
                "django.template.context_processors.request",
                "django.contrib.auth.context_processors.auth",
                "django.template.context_processors.i18n",
                "django.template.context_processors.media",
                "django.template.context_processors.static",
                "django.template.context_processors.tz",
                "django.contrib.messages.context_processors.messages",
                "campus_market_api.users.context_processors.allauth_settings",
            ],
        },
    },
]

# https://docs.djangoproject.com/en/dev/ref/settings/#form-renderer
FORM_RENDERER = "django.forms.renderers.TemplatesSetting"

# http://django-crispy-forms.readthedocs.io/en/latest/install.html#template-packs
CRISPY_TEMPLATE_PACK = "bootstrap5"
CRISPY_ALLOWED_TEMPLATE_PACKS = "bootstrap5"

# FIXTURES
# ------------------------------------------------------------------------------
# https://docs.djangoproject.com/en/dev/ref/settings/#fixture-dirs
FIXTURE_DIRS = (str(APPS_DIR / "fixtures"),)

# SECURITY
# ------------------------------------------------------------------------------
# https://docs.djangoproject.com/en/dev/ref/settings/#session-cookie-httponly
SESSION_COOKIE_HTTPONLY = True
# https://docs.djangoproject.com/en/dev/ref/settings/#csrf-cookie-httponly
#
# Deliberately the Django default (False), not the `True` the template shipped.
# The SPA is a same-origin client with no server-rendered forms, so it has to
# read the token from somewhere to put it in X-CSRFToken, and `HttpOnly` would
# only stop *its own JavaScript* from doing that - every unsafe request would
# come back 403 with no way for the client to recover.
#
# The flag also buys nothing here: /api/v1/session/ already returns the same
# token in its JSON body (the contract asks for it), so any script that could
# read the cookie already has the value. Django's own documentation says as
# much - HttpOnly on the CSRF cookie offers no practical protection, because
# the threat CSRF defends against is cross-*domain*, and an attacker able to
# read the cookie is already running script in the page.
CSRF_COOKIE_HTTPONLY = False
# https://docs.djangoproject.com/en/dev/ref/settings/#x-frame-options
X_FRAME_OPTIONS = "DENY"

# EMAIL
# ------------------------------------------------------------------------------
# https://docs.djangoproject.com/en/dev/ref/settings/#email-backend
EMAIL_BACKEND = env(
    "DJANGO_EMAIL_BACKEND",
    default="django.core.mail.backends.smtp.EmailBackend",
)
# https://docs.djangoproject.com/en/dev/ref/settings/#email-timeout
EMAIL_TIMEOUT = 5
EMAIL_HOST = env("EMAIL_HOST", default="127.0.0.1")
EMAIL_PORT = env.int("EMAIL_PORT", default=1025)
EMAIL_HOST_USER = env("EMAIL_HOST_USER", default="")
EMAIL_HOST_PASSWORD = env("EMAIL_HOST_PASSWORD", default="")
EMAIL_USE_TLS = env.bool("EMAIL_USE_TLS", default=False)
EMAIL_USE_SSL = env.bool("EMAIL_USE_SSL", default=False)
DEFAULT_FROM_EMAIL = env(
    "DEFAULT_FROM_EMAIL",
    default="Campus Market <no-reply@localhost>",
)

# CACHES
# ------------------------------------------------------------------------------
# Valkey/Redis through django-redis. The cache is load-bearing, not decorative:
# django-allauth stores TOTP replay protection and login rate-limit counters in
# it, so a shared cache is required for those to work across worker processes.
REDIS_URL = env("REDIS_URL", default="redis://localhost:6379/0")
REDIS_SSL = REDIS_URL.startswith("rediss://")
REDIS_CACHE_URL = env("REDIS_CACHE_URL", default=REDIS_URL)

CACHES = {
    "default": {
        "BACKEND": "django_redis.cache.RedisCache",
        "LOCATION": REDIS_CACHE_URL,
        "OPTIONS": {
            "CLIENT_CLASS": "django_redis.client.DefaultClient",
            "IGNORE_EXCEPTIONS": False,
        },
        "KEY_PREFIX": "campus",
    },
}

# CHANNELS / REALTIME
# ------------------------------------------------------------------------------
# The realtime layer lives on the same Valkey the cache uses. A distinct key
# prefix keeps channel groups (short-lived pub/sub namespaces) from colliding
# with cache keys.
CHANNEL_LAYERS = {
    "default": {
        "BACKEND": "channels_redis.core.RedisChannelLayer",
        "CONFIG": {
            "hosts": [REDIS_URL],
            "prefix": "campus-channels",
        },
    },
}

# Which WebSocket origins may upgrade a connection, by exact scheme://host[:port].
# Fail closed: an empty set rejects every cross-origin upgrade. The SPA is
# same-origin in production (the connection's Origin equals the server's own
# origin); development trusts the Vite dev origin, see local.py / e2e.py.
WS_ALLOWED_ORIGINS = env.list("WS_ALLOWED_ORIGINS", default=[])

# ADMIN
# ------------------------------------------------------------------------------
# Django Admin URL.
ADMIN_URL = "admin/"
# https://docs.djangoproject.com/en/dev/ref/settings/#admins
ADMINS = [("""Campus Market""", "campus-market@localhost")]
# https://docs.djangoproject.com/en/dev/ref/settings/#managers
MANAGERS = ADMINS
# https://cookiecutter-django.readthedocs.io/en/latest/settings.html#other-environment-settings
# Force the `admin` sign in process to go through the `django-allauth` workflow.
# Defaults to True: the admin must never have its own independent sign-in path,
# because the allauth login stage is what enforces the mandatory TOTP step for
# staff accounts.
DJANGO_ADMIN_FORCE_ALLAUTH = env.bool("DJANGO_ADMIN_FORCE_ALLAUTH", default=True)

# PUBLIC SITE CONFIGURATION
# ------------------------------------------------------------------------------
# Everything `GET /api/v1/config/` returns, and nothing else. Requirement
# CONFIG-01: the school, its locations, the contact channel and the
# terms/privacy/trade text are *deployment* configuration. The institution's
# name is deliberately not in the source tree (REQUIREMENTS.md: 学校名称保密),
# so every value here is read from the environment and defaults to empty.
#
# Empty is a meaningful value, not a placeholder to fill in: it means "this
# deployment has not configured it", and the client is required to show its own
# honest fallback rather than have the server invent text. The project does not
# ship terms, a privacy notice or a trade policy of its own - writing plausible
# ones here would be exactly the "虚构校园条款" the stage forbids, and a
# fabricated contact address is worse than none.
#
# These are plain text. The API does not accept or emit HTML for them, and the
# client renders them escaped with line breaks preserved.
SITE_NAME = env.str("SITE_NAME", default="")
CAMPUS_NAME = env.str("CAMPUS_NAME", default="")
SITE_CONTACT = env.str("SITE_CONTACT", default="")
SITE_TERMS = env.str("SITE_TERMS", default="")
SITE_PRIVACY = env.str("SITE_PRIVACY", default="")
SITE_TRADE_RULES = env.str("SITE_TRADE_RULES", default="")

# The payload also carries one number rather than only text - the per-listing
# image limit. It is NOT a setting: the domain fixes it
# (``listings.models.MAX_LISTING_IMAGES``, and a database constraint is derived
# from it), so the endpoint publishes that constant instead of introducing a
# second, editable source of truth for the same rule.

# TEST-ONLY CAPABILITIES
# ------------------------------------------------------------------------------
# There is one such capability, and it is turned on by exactly one settings
# module: ``config.settings.e2e``.
#
# ``ALLOW_E2E_TEST_HELPERS`` gates the ``e2e_create_admin`` / ``e2e_cleanup``
# management commands. They create accounts with a chosen TOTP secret and delete
# accounts in bulk, which is a thing only an isolated test database may do - so
# the capability is off unless the settings module says the database is a
# disposable one. There is deliberately no HTTP view behind this flag: a test
# helper reachable over the network would be a helper reachable by anyone who
# finds it, and this project will not ship one.
ALLOW_E2E_TEST_HELPERS = False

# STATIC FILES AND THE ADMIN OUTSIDE DEVELOPMENT
# ------------------------------------------------------------------------------
# ``/static/`` is served by WhiteNoise (see MIDDLEWARE), which reads
# ``STATIC_ROOT`` when the process starts. That is what lets a DEBUG-off
# environment - the E2E one, whose whole point is to behave like production -
# render a styled admin: run ``collectstatic`` first, then start the server.
# Django's own ``staticfiles_urlpatterns()`` is *not* the mechanism here and is
# mounted only when DEBUG is on; see config/urls.py for why it cannot be.

# LOGGING
# ------------------------------------------------------------------------------
# https://docs.djangoproject.com/en/dev/ref/settings/#logging
# See https://docs.djangoproject.com/en/dev/topics/logging for
# more details on how to customize your logging configuration.
LOGGING = {
    "version": 1,
    "disable_existing_loggers": False,
    "formatters": {
        "verbose": {
            "format": "%(levelname)s %(asctime)s %(module)s %(process)d %(thread)d %(message)s",
        },
    },
    "handlers": {
        "console": {
            "level": "DEBUG",
            "class": "logging.StreamHandler",
            "formatter": "verbose",
        },
    },
    "root": {"level": "INFO", "handlers": ["console"]},
}

# Celery
# ------------------------------------------------------------------------------
if USE_TZ:
    # https://docs.celeryq.dev/en/stable/userguide/configuration.html#std:setting-timezone
    CELERY_TIMEZONE = TIME_ZONE
# https://docs.celeryq.dev/en/stable/userguide/configuration.html#std:setting-broker_url
CELERY_BROKER_URL = env("CELERY_BROKER_URL", default=REDIS_URL)
# https://docs.celeryq.dev/en/stable/userguide/configuration.html#redis-backend-use-ssl
CELERY_BROKER_USE_SSL = {"ssl_cert_reqs": ssl.CERT_NONE} if REDIS_SSL else None
# https://docs.celeryq.dev/en/stable/userguide/configuration.html#std:setting-result_backend
CELERY_RESULT_BACKEND = REDIS_URL
# https://docs.celeryq.dev/en/stable/userguide/configuration.html#redis-backend-use-ssl
CELERY_REDIS_BACKEND_USE_SSL = CELERY_BROKER_USE_SSL
# https://docs.celeryq.dev/en/stable/userguide/configuration.html#result-extended
CELERY_RESULT_EXTENDED = True
# https://docs.celeryq.dev/en/stable/userguide/configuration.html#result-backend-always-retry
# https://github.com/celery/celery/pull/6122
CELERY_RESULT_BACKEND_ALWAYS_RETRY = True
# https://docs.celeryq.dev/en/stable/userguide/configuration.html#result-backend-max-retries
CELERY_RESULT_BACKEND_MAX_RETRIES = 10
# https://docs.celeryq.dev/en/stable/userguide/configuration.html#std:setting-accept_content
CELERY_ACCEPT_CONTENT = ["json"]
# https://docs.celeryq.dev/en/stable/userguide/configuration.html#std:setting-task_serializer
CELERY_TASK_SERIALIZER = "json"
# https://docs.celeryq.dev/en/stable/userguide/configuration.html#std:setting-result_serializer
CELERY_RESULT_SERIALIZER = "json"
# https://docs.celeryq.dev/en/stable/userguide/configuration.html#task-time-limit
# TODO: set to whatever value is adequate in your circumstances
CELERY_TASK_TIME_LIMIT = 5 * 60
# https://docs.celeryq.dev/en/stable/userguide/configuration.html#task-soft-time-limit
# TODO: set to whatever value is adequate in your circumstances
CELERY_TASK_SOFT_TIME_LIMIT = 60
# https://docs.celeryq.dev/en/stable/userguide/configuration.html#beat-scheduler
CELERY_BEAT_SCHEDULER = "django_celery_beat.schedulers:DatabaseScheduler"
# https://docs.celeryq.dev/en/stable/userguide/configuration.html#worker-send-task-events
CELERY_WORKER_SEND_TASK_EVENTS = True
# https://docs.celeryq.dev/en/stable/userguide/configuration.html#std-setting-task_send_sent_event
CELERY_TASK_SEND_SENT_EVENT = True
# https://docs.celeryq.dev/en/stable/userguide/configuration.html#worker-hijack-root-logger
CELERY_WORKER_HIJACK_ROOT_LOGGER = False

# The outbox sweep is a periodic task, registered in django-celery-beat by the
# ``core`` data migration (a 10s IntervalSchedule for ``core.publish_outbox``) so
# it survives the DatabaseScheduler. It only touches rows with
# ``published_at IS NULL``, so it is idempotent and safe to run frequently.
# (A static ``CELERY_BEAT_SCHEDULE`` here would be silently ignored by the
# DatabaseScheduler configured above.)
# django-allauth
# ------------------------------------------------------------------------------
# Email is the only identifier: there is no username field anywhere in the
# project (ACCOUNT_USER_MODEL_USERNAME_FIELD = None is mirrored by the custom
# user model, which sets username = None).
ACCOUNT_ALLOW_REGISTRATION = env.bool("DJANGO_ACCOUNT_ALLOW_REGISTRATION", True)
ACCOUNT_LOGIN_METHODS = {"email"}
ACCOUNT_SIGNUP_FIELDS = ["email*", "password1*", "password2*"]
ACCOUNT_USER_MODEL_USERNAME_FIELD = None
# Verification links are single-use, expiring tokens handled entirely by
# allauth; we never build a verification endpoint of our own.
ACCOUNT_EMAIL_VERIFICATION = "mandatory"
ACCOUNT_EMAIL_VERIFICATION_BY_CODE_ENABLED = False
ACCOUNT_CONFIRM_EMAIL_ON_GET = True
ACCOUNT_EMAIL_CONFIRMATION_EXPIRE_DAYS = 3
# allauth uses Django's default token generator for password reset, so the
# reset link lifetime is Django's PASSWORD_RESET_TIMEOUT (seconds), not an
# ACCOUNT_* setting. 3 days, matching the confirmation-link lifetime.
PASSWORD_RESET_TIMEOUT = 3 * 24 * 60 * 60
# Rate limits are allauth's defaults, deliberately *not* overridden.
#
# The shape of an entry is "<amount>/<duration>[/<per>]", and the "per" part has
# to match what the call site supplies. "login" is applied by a view decorator
# that supplies no key, so an override adding "/key" to it raises
# ImproperlyConfigured("ratelimit configured per key but no key specified") on
# every login - which is exactly what an earlier draft of this file did.
# Upstream already separates the two concerns: "login" is per IP, and
# "login_failed" is per key. There is no downstream gain worth that class of
# mistake, so the defaults stand.
#
# The related requirement is about endpoints, not numbers: no anonymous
# "resend verification email" endpoint may be added that bypasses these limits.
ACCOUNT_ADAPTER = "campus_market_api.users.adapters.AccountAdapter"
ACCOUNT_FORMS = {"signup": "campus_market_api.users.forms.UserSignupForm"}
SOCIALACCOUNT_ADAPTER = "campus_market_api.users.adapters.SocialAccountAdapter"
SOCIALACCOUNT_FORMS = {"signup": "campus_market_api.users.forms.UserSocialSignupForm"}

# MFA (TOTP). Only TOTP and its recovery codes are offered: WebAuthn needs a
# verified origin and is out of scope for the first release.
MFA_SUPPORTED_TYPES = ["totp", "recovery_codes"]
MFA_TOTP_ISSUER = "Campus Market"
MFA_RECOVERY_CODES_SHOW_ONCE = True
# MFA_TOTP_INSECURE_BYPASS_CODE is deliberately NOT configured. It exists
# upstream for manual development, but it would be an authentication bypass in
# an admin path, and tests generate real TOTP codes instead.

# Headless (browser) client. The SPA talks to /_allauth/browser/v1/ and gets
# a session cookie plus a CSRF token from allauth itself; /api/v1/session/ only
# bootstraps those values, it does not authenticate anybody.
#
# The token strategy is left at the upstream default
# (allauth.headless.tokens.strategies.sessions.SessionTokenStrategy), which is
# the cookie/session strategy. HEADLESS_TOKEN_STRATEGY takes a dotted class
# path, not a keyword.
HEADLESS_CLIENTS = ("browser",)
# The headed allauth views stay mounted: the Django admin signs in through
# them (DJANGO_ADMIN_FORCE_ALLAUTH) and they are the fallback when a mail link
# is opened directly in a browser.
HEADLESS_ONLY = False
HEADLESS_SERVE_SPECIFICATION = True

# Where the SPA is served. Mail links must point at the *frontend*, not at the
# backend: the one-time token in the link is consumed by the SPA, which posts it
# straight back to /_allauth/browser/v1/. A link pointing at the backend would
# open allauth's own page instead of the product's, and - because a mail link is
# a plain GET with the token in the query string - would write the token into
# the backend's access log on the way.
#
# Empty is the safe default and means "not configured": allauth then falls back
# to its own pages, which is what production should have until a real domain is
# set. local.py fills this in for development.
#
# An empty value and an unset one are treated the same on purpose: django-environ
# returns "" for `FRONTEND_BASE_URL=`, it does not fall back to `default`.
FRONTEND_BASE_URL = env.str("FRONTEND_BASE_URL", default="").strip().rstrip("/")

# The SPA's routes for the flows that leave the browser by mail. `{key}` is
# substituted by allauth (allauth.core.internal.httpkit.render_url). It sits
# *after* the "?", so allauth percent-encodes the value as a query parameter
# rather than path-quoting it - which is what the SPA reads (`route.query.key`).
# The same token is then posted back as `{"key": ...}` to auth/email/verify and
# auth/password/reset, so no second format has to be kept in sync.
_FRONTEND_ROUTES = {
    "account_confirm_email": "/verify-email?key={key}",
    "account_reset_password_from_key": "/reset-password?key={key}",
    # No token: where "you already have an account" mails send the user to
    # start a reset, and where a signup is started.
    "account_reset_password": "/forgot-password",
    "account_signup": "/register",
}


def build_headless_frontend_urls(base_url: str) -> dict:
    """The ``HEADLESS_FRONTEND_URLS`` mapping for one frontend base URL.

    A function rather than an inline expression because the base URL is not
    final when this module runs: ``local.py`` imports ``*`` from here and only
    then supplies its own development default, so a value computed eagerly here
    would be built from the empty production default and the dev server would
    silently keep sending mail links to allauth's own pages.
    """
    if not base_url:
        return {}
    return {name: f"{base_url}{route}" for name, route in _FRONTEND_ROUTES.items()}


# An explicit mapping always wins, so a deployment can point one flow somewhere
# else (a different domain, a native app's deep link) without patching this file.
HEADLESS_FRONTEND_URLS = env.json("HEADLESS_FRONTEND_URLS", default={}) or (
    build_headless_frontend_urls(FRONTEND_BASE_URL)
)

# django-rest-framework
# -------------------------------------------------------------------------------
# Session authentication only. DRF TokenAuthentication is intentionally absent:
# the project has one authentication mechanism (allauth sessions + CSRF) and a
# second parallel token path would be an undocumented bypass of the MFA stage.
REST_FRAMEWORK = {
    "DEFAULT_AUTHENTICATION_CLASSES": (
        "rest_framework.authentication.SessionAuthentication",
    ),
    "DEFAULT_PERMISSION_CLASSES": ("rest_framework.permissions.IsAuthenticated",),
    "DEFAULT_SCHEMA_CLASS": "drf_spectacular.openapi.AutoSchema",
    "DEFAULT_FILTER_BACKENDS": (
        "django_filters.rest_framework.DjangoFilterBackend",
        "rest_framework.filters.OrderingFilter",
    ),
    "DEFAULT_PAGINATION_CLASS": "campus_market_api.core.pagination.StandardPagination",
    "PAGE_SIZE": 20,
    "EXCEPTION_HANDLER": "campus_market_api.core.errors.api_exception_handler",
}

# django-cors-headers - https://github.com/adamchainz/django-cors-headers#setup
# Empty by default. The SPA is expected to proxy /api and /_allauth to this
# server in development, which keeps cookies same-origin (SameSite=Lax) and
# makes CSRF behave exactly as it does in production.
CORS_URLS_REGEX = r"^/(api|_allauth)/.*$"
CORS_ALLOW_CREDENTIALS = True
CORS_ALLOWED_ORIGINS = env.list("CORS_ALLOWED_ORIGINS", default=[])
CSRF_TRUSTED_ORIGINS = env.list("CSRF_TRUSTED_ORIGINS", default=[])

# By Default swagger ui is available only to admin user(s). You can change permission classes to change that
# See more configuration options at https://drf-spectacular.readthedocs.io/en/latest/settings.html#settings
SPECTACULAR_SETTINGS = {
    "TITLE": "Campus Market API",
    "DESCRIPTION": "Campus C2C second-hand marketplace backend API.",
    "VERSION": "0.1.0-candidate",
    "SERVE_PERMISSIONS": ["rest_framework.permissions.IsAdminUser"],
    "SCHEMA_PATH_PREFIX": "/api/",
    "COMPONENT_SPLIT_REQUEST": True,
}

# django-unfold - https://unfoldadmin.com/docs/configuration/overview/
UNFOLD = {
    "SITE_TITLE": "Campus Market Ops",
    "SITE_HEADER": "Campus Market Operations",
    "SITE_URL": "/",
    "SHOW_HISTORY": True,
    "SHOW_VIEW_ON_SITE": False,
    "DASHBOARD_CALLBACK": "campus_market_api.core.admin_dashboard.dashboard_callback",
    "ENVIRONMENT": "campus_market_api.core.admin_dashboard.environment_callback",
}

# CAMPUS MARKET
# ------------------------------------------------------------------------------
# Uploads are private files: they are never written under MEDIA_ROOT and are
# never served by a static file handler. Every read goes through an
# authenticated view that resolves ownership/permission server side.
# An *unset* value and an empty one are treated the same on purpose. django-environ
# returns the empty string for ``UPLOAD_ROOT=`` (it does not fall back to
# ``default``), and ``FileSystemStorage(location="")`` resolves relative to the
# process's working directory - so a blank setting scattered uploads into
# whatever directory the server happened to be started from, and two deployments
# that started differently would disagree about where the files live.
UPLOAD_ROOT = env.str("UPLOAD_ROOT", default="").strip() or str(
    BASE_DIR / "private_uploads",
)
UPLOAD_MAX_BYTES = env.int("UPLOAD_MAX_BYTES", default=5 * 1024 * 1024)
# Pillow refuses images above this many pixels, which bounds decompression
# bombs (a small file can otherwise decode into gigabytes of bitmap).
UPLOAD_MAX_IMAGE_PIXELS = env.int("UPLOAD_MAX_IMAGE_PIXELS", default=40_000_000)
# Closed set of accepted image formats, resolved by actually decoding the file.
UPLOAD_ALLOWED_IMAGE_FORMATS = ("JPEG", "PNG", "WEBP")
# Longest edge of the stored, re-encoded image. Uploads are never stored as
# received: they are decoded, rotated, stripped of metadata and re-encoded.
UPLOAD_MAX_EDGE = env.int("UPLOAD_MAX_EDGE", default=2048)
# Grace window before an unreferenced upload is marked ORPHAN (phase 1), and
# again before an ORPHAN is actually deleted (phase 2). See uploads/tasks.py.
UPLOAD_CLEANUP_GRACE_SECONDS = env.int(
    "UPLOAD_CLEANUP_GRACE_SECONDS",
    default=24 * 60 * 60,
)
UPLOAD_CLEANUP_BATCH_SIZE = env.int("UPLOAD_CLEANUP_BATCH_SIZE", default=200)

# Orders integration seam. The orders app is not implemented in this batch;
# see campus_market_api/listings/slots.py for why this must not silently
# default to "no order holds a slot" once that app exists.
CAMPUS_ORDERS_APP = "campus_market_api.orders"

# MESSAGING (S3-01)
# ------------------------------------------------------------------------------
# Message body limits and keyset-pagination bounds. The length is a domain
# ceiling, not a suggestion; the page limit is both the default page size and
# the hard ceiling a client cannot lift (mirrors StandardPagination.max_page_size).
MESSAGE_MAX_LENGTH = env.int("MESSAGE_MAX_LENGTH", default=4000)
MESSAGE_PAGE_LIMIT = env.int("MESSAGE_PAGE_LIMIT", default=50)
MESSAGE_OUTBOX_RETRY_SECONDS = env.int("MESSAGE_OUTBOX_RETRY_SECONDS", default=10)
