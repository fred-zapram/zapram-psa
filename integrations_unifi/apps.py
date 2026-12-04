from django.apps import AppConfig
from django.utils.translation import gettext_lazy as _


class IntegrationsUnifiConfig(AppConfig):
    default_auto_field = "django.db.models.BigAutoField"
    name = "integrations_unifi"
    verbose_name = _("Intégration UniFi")

    def ready(self):
        from espace.templatetags.espace import ICONES
        ICONES.setdefault("reseau", '<rect x="9" y="3" width="6" height="5" rx="1"/><rect x="3" y="16" width="6" height="5" rx="1"/>'
                                    '<rect x="15" y="16" width="6" height="5" rx="1"/><path d="M12 8v4M6 16v-4h12v4"/>')
