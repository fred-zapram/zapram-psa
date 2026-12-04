from django.apps import AppConfig
from django.utils.translation import gettext_lazy as _


class IntegrationsZoomConfig(AppConfig):
    default_auto_field = "django.db.models.BigAutoField"
    name = "integrations_zoom"
    verbose_name = _("Intégration Zoom")
