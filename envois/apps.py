from django.apps import AppConfig
from django.utils.translation import gettext_lazy as _


class EnvoisConfig(AppConfig):
    default_auto_field = "django.db.models.BigAutoField"
    name = "envois"
    verbose_name = _("Envois par e-mail")
