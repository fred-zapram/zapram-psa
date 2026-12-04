from django.apps import AppConfig
from django.utils.translation import gettext_lazy as _


class DroitsConfig(AppConfig):
    default_auto_field = "django.db.models.BigAutoField"
    name = "droits"
    verbose_name = _("Droits d'accès")

    def ready(self):
        from django.db.models.signals import post_migrate
        post_migrate.connect(creer_modules, sender=self)

        from espace.templatetags.espace import ICONES
        ICONES.update({
            "projet": '<path d="M4 5h16M4 12h10M4 19h6"/><circle cx="18" cy="16" r="3"/><path d="m20.2 18.2 1.8 1.8"/>',
            "produits": '<path d="M12 3 3 7.5v9L12 21l9-4.5v-9z"/><path d="M3 7.5 12 12l9-4.5M12 12v9"/>',
            "poignee": '<circle cx="9" cy="6" r="1"/><circle cx="15" cy="6" r="1"/><circle cx="9" cy="12" r="1"/><circle cx="15" cy="12" r="1"/><circle cx="9" cy="18" r="1"/><circle cx="15" cy="18" r="1"/>',
            "droits": '<path d="M12 3 4 6v6c0 4.5 3.4 8.3 8 9 4.6-.7 8-4.5 8-9V6z"/><path d="m8.8 12 2.3 2.3 4.4-4.6"/>',
        })


def creer_modules(**kwargs):
    from .modules import creer_modules_manquants
    creer_modules_manquants()
