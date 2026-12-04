from django.apps import AppConfig
from django.utils.translation import gettext_lazy as _


class IntegrationsAnnuairesConfig(AppConfig):
    name = "integrations_annuaires"
    verbose_name = _("Annuaires clients (Entra ID, Google Workspace, SCIM, Active Directory)")
    default_auto_field = "django.db.models.BigAutoField"
