from django.apps import AppConfig
from django.utils.translation import gettext_lazy as _


class IntegrationsConfig(AppConfig):
    default_auto_field = "django.db.models.BigAutoField"
    name = "integrations"
    verbose_name = _("Intégrations")

    def ready(self):
        # Chaque app integrations_<code> déclare son connecteur dans connecteur.py.
        from django.utils.module_loading import autodiscover_modules
        autodiscover_modules("connecteur")

        from espace.templatetags.espace import ICONES
        ICONES.setdefault("integration", '<path d="M9 3v4M15 3v4"/><path d="M6 7h12v4a6 6 0 0 1-12 0z"/><path d="M12 17v4"/>')
