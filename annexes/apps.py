from django.apps import AppConfig
from django.utils.translation import gettext_lazy as _


class AnnexesConfig(AppConfig):
    default_auto_field = "django.db.models.BigAutoField"
    name = "annexes"
    verbose_name = _("Annexes des devis")

    def ready(self):
        from . import signaux  # noqa: F401  (reprise des annexes d'une version à l'autre)
        # Envoi en signature (Docuseal) : le module de signature demande les annexes
        # PDF à joindre après le devis. Branché seulement s'il est installé.
        try:
            from commercial.signaux import collecter_annexes
        except ImportError:
            return
        collecter_annexes.connect(signaux.annexes_signature, dispatch_uid="annexes_signature")
