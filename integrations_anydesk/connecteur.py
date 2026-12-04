"""Connecteur AnyDesk : prise en main depuis un ticket avec le lien anydesk: (voir prise_en_main)."""
from integrations.base import Champ
from integrations.registre import enregistrer
from prise_en_main.outils import ConnecteurDistance
from django.utils.translation import gettext_lazy as _
from django.utils.translation import gettext_lazy


@enregistrer
class AnyDesk(ConnecteurDistance):
    code = "anydesk"
    nom = "AnyDesk"
    editeur = gettext_lazy("AnyDesk Software")
    description = (_("Bouton « Prendre la main » sur les tickets pour les postes équipés d'AnyDesk : "
                   "ouvre AnyDesk sur le bon ID ou alias, note la prise en main et lance le chrono."))
    site = "https://anydesk.com/fr"
    aide = (gettext_lazy("AnyDesk doit être installé sur votre poste : le bouton « Prendre la main » l'ouvre avec le lien "
            "anydesk:<ID>. Les alias (nom@ad) sont acceptés. Aucun mot de passe n'est enregistré dans le PSA."))
    format_lien = "anydesk:{id}"
    prefixes_lien = ("anydesk:",)

    @property
    def champs(self):
        return (
            Champ("url_telechargement", _("Lien de téléchargement pour les clients"), type="url",
                  defaut="https://anydesk.com/fr/downloads",
                  aide=_("Ou le lien de votre client AnyDesk personnalisé.")),
            *self.champs_communs, self.champ_format())
