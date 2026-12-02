from django.apps import AppConfig


class EspaceConfig(AppConfig):
    """Écrans de travail du CRM (l'admin Django reste pour les réglages)."""
    default_auto_field = "django.db.models.BigAutoField"
    name = "espace"
    verbose_name = "Espace de travail"
