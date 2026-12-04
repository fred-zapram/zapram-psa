from django.apps import AppConfig
from django.utils.translation import gettext_lazy as _


class VisioConfig(AppConfig):
    default_auto_field = "django.db.models.BigAutoField"
    name = "visio"
    verbose_name = _("Visioconférence")

    def ready(self):
        from espace.templatetags.espace import ICONES
        ICONES.setdefault("visio", '<rect x="2.5" y="6" width="13" height="12" rx="2"/><path d="m15.5 10.5 6-3.5v10l-6-3.5z"/>')
