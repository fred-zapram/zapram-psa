from django.apps import AppConfig


class IntegrationsAnnuairesConfig(AppConfig):
    name = "integrations_annuaires"
    verbose_name = "Annuaires clients (Entra ID, Google Workspace, SCIM, Active Directory)"
    default_auto_field = "django.db.models.BigAutoField"
