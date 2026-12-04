from django.apps import AppConfig
from django.utils.translation import gettext_lazy as _


class IntegrationsPax8Config(AppConfig):
    default_auto_field = "django.db.models.BigAutoField"
    name = "integrations_pax8"
    verbose_name = _("Intégration Pax8")

    def ready(self):
        from espace.templatetags.espace import ICONES
        ICONES.setdefault("colis", '<path d="M3 7.5 12 3l9 4.5v9L12 21l-9-4.5z"/><path d="m3 7.5 9 4.5 9-4.5"/><path d="M12 12v9"/><path d="m7.5 5.2 9 4.6"/>')
