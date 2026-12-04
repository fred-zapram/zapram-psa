from django.apps import AppConfig
from django.utils.translation import gettext_lazy as _


class IntegrationsRustdeskConfig(AppConfig):
    default_auto_field = "django.db.models.BigAutoField"
    name = "integrations_rustdesk"
    verbose_name = _("Intégration RustDesk")
