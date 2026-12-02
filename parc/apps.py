from django.apps import AppConfig


class ParcConfig(AppConfig):
    default_auto_field = "django.db.models.BigAutoField"
    name = "parc"
    verbose_name = "Parc et périmètre des contrats"

    def ready(self):
        from django.db.models.signals import post_save

        from integrations.models import JournalSynchro

        from .signaux import apres_synchro
        post_save.connect(apres_synchro, sender=JournalSynchro, dispatch_uid="parc_apres_synchro")
