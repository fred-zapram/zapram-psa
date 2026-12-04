from django.apps import AppConfig
from django.utils.translation import gettext_lazy as _


class IntegrationsTdsynnexConfig(AppConfig):
    default_auto_field = "django.db.models.BigAutoField"
    name = "integrations_tdsynnex"
    verbose_name = _("Intégration TD SYNNEX")

    def ready(self):
        # Teintes des pastilles de statut de commande (les autres codes existent déjà).
        from espace.templatetags.espace import ICONES, TONS
        # Icône des grossistes, commune avec Ingram Micro (setdefault : pas de conflit).
        ICONES.setdefault("colis", '<path d="M3 7.5 12 3l9 4.5v9L12 21l-9-4.5z"/><path d="m3 7.5 9 4.5 9-4.5"/><path d="M12 12v9"/><path d="m7.5 5.2 9 4.6"/>')
        for code, ton in (("en_traitement", "attention"), ("livree", "ok"), ("annulee", "alerte")):
            TONS.setdefault(code, ton)
