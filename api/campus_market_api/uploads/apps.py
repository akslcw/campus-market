from django.apps import AppConfig
from django.utils.translation import gettext_lazy as _


class UploadsConfig(AppConfig):
    name = "campus_market_api.uploads"
    verbose_name = _("Uploads")
