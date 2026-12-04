from django.apps import AppConfig
from django.utils.translation import gettext_lazy as _


class IntegrationsDattoConfig(AppConfig):
    name = "integrations_datto"
    verbose_name = _("Datto RMM")
    default_auto_field = "django.db.models.BigAutoField"
