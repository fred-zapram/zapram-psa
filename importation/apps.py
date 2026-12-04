from django.apps import AppConfig
from django.utils.translation import gettext_lazy as _


class ImportationConfig(AppConfig):
    default_auto_field = "django.db.models.BigAutoField"
    name = "importation"
    verbose_name = _("Importation")
