"""URL map.

Three surfaces, deliberately kept apart:

* ``/api/v1/`` - the project's own JSON API, versioned. Generated SDKs and the
  web client are pointed at this and nothing else.
* ``/_allauth/browser/v1/`` - allauth's headless account API. This is *not*
  re-implemented here: signup, login, email verification, password reset and
  TOTP are allauth's, so that rate limiting, token handling and the MFA login
  stage are the upstream ones rather than a hand-rolled copy.
* ``/accounts/`` - allauth's *headed* pages. They stay mounted even though the
  web client uses the headless API, because ``secure_admin_login`` redirects an
  unauthenticated admin visitor to ``settings.LOGIN_URL`` (``account_login``).
  Without these routes the admin would have no way in that passes through the
  MFA login stage - which is the whole point of mandatory TOTP for operators.
"""

from django.conf import settings
from django.conf.urls.static import static
from django.contrib import admin
from django.contrib.staticfiles.urls import staticfiles_urlpatterns
from django.urls import include
from django.urls import path
from django.views import defaults as default_views
from django.views.generic import TemplateView
from drf_spectacular.views import SpectacularAPIView
from drf_spectacular.views import SpectacularSwaggerView

from campus_market_api.core.health import HealthLiveView
from campus_market_api.core.health import HealthReadyView

urlpatterns = [
    path("", TemplateView.as_view(template_name="pages/home.html"), name="home"),
    path(
        "about/",
        TemplateView.as_view(template_name="pages/about.html"),
        name="about",
    ),
    # Django Admin, use {% url 'admin:index' %}
    path(settings.ADMIN_URL, admin.site.urls),
    # User management
    path("users/", include("campus_market_api.users.urls", namespace="users")),
    # allauth's headed pages. Kept mounted on purpose - see the module docstring.
    path("accounts/", include("allauth.urls")),
    # allauth's headless JSON API (browser client = session + CSRF cookie).
    path("_allauth/", include("allauth.headless.urls")),
    # Media files. This is the *template's* media root and is intentionally
    # empty in this build: user uploads go to UPLOAD_ROOT and are served only
    # through the authenticated upload endpoint.
    *static(settings.MEDIA_URL, document_root=settings.MEDIA_ROOT),
]

if settings.DEBUG:
    # Development only. Static files are *not* served from here in any other
    # environment, and it is worth being precise about why, because the obvious
    # alternative does not work: ``staticfiles.views.serve`` raises ``Http404``
    # unless DEBUG is on or it is called with ``insecure=True``, so adding
    # ``staticfiles_urlpatterns()`` to a DEBUG-off urlconf produces a route
    # that 404s every request. What actually serves ``/static/`` outside
    # development is WhiteNoise (see MIDDLEWARE), which reads ``STATIC_ROOT``
    # at startup - so an environment that serves the admin has to run
    # ``collectstatic`` *before* the server starts, which is what
    # ``ops/e2e-backend.sh start`` does.
    urlpatterns += staticfiles_urlpatterns()

# API URLS
urlpatterns += [
    path("api/v1/", include("config.api_router", namespace="api_v1")),
    path("api/schema/", SpectacularAPIView.as_view(), name="api-schema"),
    path(
        "api/docs/",
        SpectacularSwaggerView.as_view(url_name="api-schema"),
        name="api-docs",
    ),
    # Probes sit at the root: the orchestrator calling them does not know about
    # API versions, and they must not enter a client's generated SDK.
    path("health/live/", HealthLiveView.as_view(), name="health-live"),
    path("health/ready/", HealthReadyView.as_view(), name="health-ready"),
]

if settings.DEBUG:
    # This allows the error pages to be debugged during development, just visit
    # these url in browser to see how these error pages look like.
    urlpatterns += [
        path(
            "400/",
            default_views.bad_request,
            kwargs={"exception": Exception("Bad Request!")},
        ),
        path(
            "403/",
            default_views.permission_denied,
            kwargs={"exception": Exception("Permission Denied")},
        ),
        path(
            "404/",
            default_views.page_not_found,
            kwargs={"exception": Exception("Page not Found")},
        ),
        path("500/", default_views.server_error),
    ]
    if "debug_toolbar" in settings.INSTALLED_APPS:
        import debug_toolbar

        urlpatterns = [
            path("__debug__/", include(debug_toolbar.urls)),
            *urlpatterns,
        ]
