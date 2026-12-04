from django.apps import AppConfig
from django.utils.translation import gettext_lazy as _


class ChronoConfig(AppConfig):
    default_auto_field = "django.db.models.BigAutoField"
    name = "chrono"
    verbose_name = _("Chrono")

    def ready(self):
        from espace.templatetags.espace import ICONES
        ICONES.update({
            "chrono": '<circle cx="12" cy="13.5" r="7.5"/><path d="M12 9.5v4l2.5 1.5"/><path d="M10 2.5h4M12 2.5V6"/>'
                      '<path d="m18.5 6.5 1.5-1.5"/>',
            "lecture": '<path d="M8 5.5v13a.8.8 0 0 0 1.2.7l10.3-6.5a.8.8 0 0 0 0-1.4L9.2 4.8A.8.8 0 0 0 8 5.5z"/>',
            "pause": '<rect x="6.5" y="5" width="3.5" height="14" rx="1"/><rect x="14" y="5" width="3.5" height="14" rx="1"/>',
            "arret": '<rect x="6" y="6" width="12" height="12" rx="2"/>',
        })
