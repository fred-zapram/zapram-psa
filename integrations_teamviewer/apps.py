from django.apps import AppConfig
from django.utils.translation import gettext_lazy as _


class IntegrationsTeamviewerConfig(AppConfig):
    default_auto_field = "django.db.models.BigAutoField"
    name = "integrations_teamviewer"
    verbose_name = _("Intégration TeamViewer")
