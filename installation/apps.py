from django.apps import AppConfig


class InstallationConfig(AppConfig):
    default_auto_field = "django.db.models.BigAutoField"
    name = "installation"
    verbose_name = "Installation"

    def ready(self):
        from django.core.signals import request_finished, request_started
        from django.db.models.signals import post_save

        from . import options
        request_started.connect(options.debut_requete, dispatch_uid="installation_options_debut")
        request_finished.connect(options.fin_requete, dispatch_uid="installation_options_fin")
        post_save.connect(options.oublier_choix, sender="installation.Installation",
                          dispatch_uid="installation_options_enregistrees")
