from django.apps import AppConfig
from django.utils.translation import gettext_lazy as _


class LanguesConfig(AppConfig):
    """Langue de l'interface : choix de chacun, langue de l'installation, formats et traductions."""
    default_auto_field = "django.db.models.BigAutoField"
    name = "langues"
    verbose_name = _("Langues")
