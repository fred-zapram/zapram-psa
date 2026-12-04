import logging

from django.apps import AppConfig, apps
from django.utils.translation import gettext as _, gettext_lazy

journal = logging.getLogger(__name__)


class ProjetsConfig(AppConfig):
    default_auto_field = "django.db.models.BigAutoField"
    name = "projets"
    verbose_name = gettext_lazy("Projets")

    def ready(self):
        from espace.templatetags.espace import ICONES

        ICONES.update({
            "horloge": '<circle cx="12" cy="13" r="8"/><path d="M12 9v4l2.5 2.5M10 2h4"/>',
            "modele": '<rect x="4" y="3" width="16" height="18" rx="2"/><path d="M8 8h8M8 12h8M8 16h5"/>',
            "colonnes": '<rect x="3" y="4" width="5" height="16" rx="1.5"/><rect x="10" y="4" width="5" height="16" rx="1.5"/>'
                        '<rect x="17" y="4" width="4" height="16" rx="1.5"/>',
            "liste": '<path d="M9 6h11M9 12h11M9 18h11"/><circle cx="4.5" cy="6" r="1"/><circle cx="4.5" cy="12" r="1"/>'
                     '<circle cx="4.5" cy="18" r="1"/>',
        })
        brancher_chrono()


def brancher_chrono():
    """Le chrono des tickets (app `chrono`) sert aussi aux tâches de projet, s'il est installé."""
    if not apps.is_installed("chrono"):
        return
    try:
        from chrono import cibles

        from .chrono import consigner, invitation, libelle, url, FormulaireArret
        cibles.enregistrer(_tache(), libelle=libelle, url=url, consigner=consigner,
                           invitation=invitation, formulaire=FormulaireArret,
                           designation=gettext_lazy("cette tâche"))
    except Exception:  # le PSA doit démarrer même si l'interface du chrono change
        journal.exception("Chrono non branché sur les tâches de projet")


def _tache():
    from .models import Tache
    return Tache
