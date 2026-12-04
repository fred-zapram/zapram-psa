from django.apps import AppConfig
from django.utils.translation import gettext_lazy as _


class IntegrationsAnydeskConfig(AppConfig):
    default_auto_field = "django.db.models.BigAutoField"
    name = "integrations_anydesk"
    verbose_name = _("Intégration AnyDesk")
