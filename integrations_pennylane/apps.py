from django.apps import AppConfig
from django.utils.translation import gettext_lazy as _


class PennylaneConfig(AppConfig):
    default_auto_field = "django.db.models.BigAutoField"
    name = "integrations_pennylane"
    verbose_name = _("Pennylane")

    def ready(self):
        from espace.templatetags.espace import ICONES
        ICONES.setdefault("facture", '<path d="M6 3h12v18l-3-2-3 2-3-2-3 2z"/><path d="M9 8h6M9 12h6M9 16h3"/>')
