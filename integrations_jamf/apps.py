from django.apps import AppConfig
from django.utils.translation import gettext_lazy as _


class IntegrationsJamfConfig(AppConfig):
    default_auto_field = "django.db.models.BigAutoField"
    name = "integrations_jamf"
    verbose_name = _("Intégration Jamf Pro")
