from django.apps import AppConfig
from django.utils.translation import gettext_lazy as _


class IntegrationsMosyleConfig(AppConfig):
    name = "integrations_mosyle"
    verbose_name = _("Mosyle (MDM Apple)")
    default_auto_field = "django.db.models.BigAutoField"
