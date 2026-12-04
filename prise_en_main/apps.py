from django.apps import AppConfig
from django.utils.translation import gettext_lazy as _


class PriseEnMainConfig(AppConfig):
    default_auto_field = "django.db.models.BigAutoField"
    name = "prise_en_main"
    verbose_name = _("Prise en main à distance")

    def ready(self):
        from espace.templatetags.espace import ICONES
        # Écran avec un pointeur : prise en main à distance.
        ICONES.setdefault("distance", '<rect x="3" y="4" width="18" height="12" rx="1.5"/><path d="M8 20h8M12 16v4"/>'
                                      '<path d="m10 8 4.5 2-2 .6-.6 2z"/>')
