from django.apps import AppConfig
from django.utils.translation import gettext_lazy as _


class IntegrationsInfomaniakConfig(AppConfig):
    default_auto_field = "django.db.models.BigAutoField"
    name = "integrations_infomaniak"
    verbose_name = _("Intégration Infomaniak")

    def ready(self):
        from espace.templatetags.espace import ICONES
        ICONES.setdefault("nuage", '<path d="M7 18a4.5 4.5 0 0 1-.6-8.96A6 6 0 0 1 18 10.2 4 4 0 0 1 17.5 18z"/>')
