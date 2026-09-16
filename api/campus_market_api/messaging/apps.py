from django.apps import AppConfig


class MessagingConfig(AppConfig):
    name = "campus_market_api.messaging"
    verbose_name = "Messaging"
    default_auto_field = "django.db.models.BigAutoField"

    def ready(self):
        # Imported for the receivers' side effects: logout and account-state
        # changes must revoke live WebSocket connections.
        from campus_market_api.messaging import signals  # noqa: PLC0415, F401
