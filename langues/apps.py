from django.apps import AppConfig
from django.utils.translation import gettext_lazy as _


class LanguesConfig(AppConfig):
    """Langue de l'interface : choix de chacun, langue de l'installation, formats et traductions."""
    default_auto_field = "django.db.models.BigAutoField"
    name = "langues"
    verbose_name = _("Langues")

    def ready(self):
        from django.core.signals import request_started
        from django.db.models.signals import post_save
        from django.test.signals import setting_changed

        from .devises import vider_cache
        # Devise principale relue à chaque requête, après un passage dans l'assistant, et quand un test
        # change PSA_DEVISE.
        request_started.connect(vider_cache, dispatch_uid="langues_devise_requete")
        setting_changed.connect(vider_cache, dispatch_uid="langues_devise_reglage")
        post_save.connect(vider_cache, sender="installation.Installation", dispatch_uid="langues_devise_installation")
        from . import services
        # Même chose pour la langue de l'installation choisie dans l'assistant.
        request_started.connect(services.vider_cache, dispatch_uid="langues_langue_requete")
        setting_changed.connect(services.vider_cache, dispatch_uid="langues_langue_reglage")
        post_save.connect(services.vider_cache, sender="installation.Installation",
                          dispatch_uid="langues_langue_installation")
        from .libelles import traduire_noms_des_modeles
        traduire_noms_des_modeles()
