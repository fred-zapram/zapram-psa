from django.apps import AppConfig
from django.utils.translation import gettext_lazy as _


class IntegrationsIntuneConfig(AppConfig):
    default_auto_field = "django.db.models.BigAutoField"
    name = "integrations_intune"
    verbose_name = _("Intégration Microsoft Intune")
