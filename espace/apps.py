from django.apps import AppConfig
from django.utils.translation import gettext_lazy as _


class EspaceConfig(AppConfig):
    """Écrans de travail du CRM (l'admin Django reste pour les réglages)."""
    default_auto_field = "django.db.models.BigAutoField"
    name = "espace"
    verbose_name = _("Espace de travail")
