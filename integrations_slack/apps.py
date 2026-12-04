from django.apps import AppConfig
from django.utils.translation import gettext_lazy as _


class IntegrationsSlackConfig(AppConfig):
    default_auto_field = "django.db.models.BigAutoField"
    name = "integrations_slack"
    verbose_name = _("Intégration Slack")

    def ready(self):
        from espace.templatetags.espace import ICONES
        ICONES.setdefault("bulle", '<path d="M4 5h16a1 1 0 0 1 1 1v10a1 1 0 0 1-1 1h-7l-5 4v-4H4a1 1 0 0 1-1-1V6a1 1 0 0 1 1-1z"/><path d="M8 10h8M8 13h5"/>')
