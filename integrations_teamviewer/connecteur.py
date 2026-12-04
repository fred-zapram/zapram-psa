"""Connecteur TeamViewer : prise en main depuis un ticket avec le lien teamviewer10:// (voir prise_en_main)."""
from django.utils.translation import gettext_lazy
from integrations.base import Champ
from integrations.registre import enregistrer
from prise_en_main.outils import ConnecteurDistance
from django.utils.translation import gettext_lazy as _


@enregistrer
class TeamViewer(ConnecteurDistance):
    code = "teamviewer"
    nom = "TeamViewer"
    editeur = "TeamViewer"
    description = (_("Bouton « Prendre la main » sur les tickets pour les postes équipés de TeamViewer : "
                   "ouvre TeamViewer sur le bon ID, note la prise en main dans le ticket et lance le chrono."))
    site = "https://www.teamviewer.com/fr/"
    aide = (gettext_lazy("TeamViewer doit être installé sur votre poste : le bouton « Prendre la main » l'ouvre avec le lien "
            "teamviewer10://control?device=<ID>. Vos clients utilisent TeamViewer QuickSupport (ou le module "
            "personnalisé de votre licence). Aucun mot de passe n'est enregistré dans le PSA."))
    format_lien = "teamviewer10://control?device={id}"
    prefixes_lien = ("teamviewer",)

    @property
    def champs(self):
        return (
            Champ("url_telechargement", _("Lien de téléchargement pour les clients"), type="url",
                  defaut="https://www.teamviewer.com/fr/telecharger/",
                  aide=_("Ex. la page de TeamViewer QuickSupport, ou le lien de votre module personnalisé.")),
            *self.champs_communs, self.champ_format())
