from django.apps import AppConfig
from django.utils.translation import gettext_lazy as _


class CommandesConfig(AppConfig):
    default_auto_field = "django.db.models.BigAutoField"
    name = "commandes"
    verbose_name = _("Bons de commande")

    def ready(self):
        from espace.templatetags.espace import ICONES

        from . import signaux  # noqa: F401  (création automatique à la signature du devis)

        ICONES.update({
            "bon_commande": '<rect x="5" y="4" width="14" height="17" rx="2"/><path d="M9 4V3h6v1"/>'
                            '<path d="m8.5 11 1.5 1.5 3-3M8.5 16.5h7"/>',
            "camion": '<path d="M3 6h11v10H3z"/><path d="M14 9h4l3 3.5V16h-7"/>'
                      '<circle cx="7" cy="17.5" r="1.8"/><circle cx="17" cy="17.5" r="1.8"/>',
            "lien": '<path d="M10 14a4 4 0 0 0 5.7 0l3-3a4 4 0 0 0-5.7-5.7l-1 1"/>'
                    '<path d="M14 10a4 4 0 0 0-5.7 0l-3 3a4 4 0 0 0 5.7 5.7l1-1"/>',
        })
