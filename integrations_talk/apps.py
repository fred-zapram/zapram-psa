from django.apps import AppConfig
from django.utils.translation import gettext_lazy as _


class IntegrationsTalkConfig(AppConfig):
    default_auto_field = "django.db.models.BigAutoField"
    name = "integrations_talk"
    verbose_name = _("Intégration Nextcloud Talk")
