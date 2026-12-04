from django.apps import AppConfig
from django.core import checks
from django.db.models.signals import post_migrate
from django.utils.translation import gettext_lazy as _


class IntegrationsFichiersConfig(AppConfig):
    default_auto_field = "django.db.models.BigAutoField"
    name = "integrations_fichiers"
    verbose_name = _("Serveur de fichiers")

    def ready(self):
        from . import connecteur, verifications
        checks.register(verifications.verifier_serveur_fichiers)
        post_migrate.connect(connecteur.aligner_interrupteurs, sender=self)
