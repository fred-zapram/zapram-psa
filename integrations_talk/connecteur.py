"""Connecteur Nextcloud Talk : une salle publique par visio, créée par l'API OCS de Talk (spreed, v4).

Pas de nouveau secret : le compte de service Nextcloud du PSA (NEXTCLOUD_URL, NEXTCLOUD_UTILISATEUR,
NEXTCLOUD_MOT_DE_PASSE, déjà utilisés pour les dossiers clients et l'agenda) crée la salle.
Pas de salle d'attente : la salle appartient au compte de service, l'agent y entre comme invité et
resterait bloqué dehors avec son client.
"""
from django.conf import settings

from integrations.base import ErreurConfiguration, ErreurConnecteur
from integrations.registre import enregistrer
from visio.outils import ConnecteurVisio
from django.utils.translation import gettext_lazy as _
from django.utils.translation import gettext_lazy

SALLE_PUBLIQUE = 3
ENTETES = {"OCS-APIRequest": "true"}


@enregistrer
class Talk(ConnecteurVisio):
    code = "talk"
    nom = gettext_lazy("Nextcloud Talk")
    editeur = "Nextcloud"
    description = (_("Bouton « Lancer une visio » sur les tickets et les rendez-vous : crée une salle Talk sur votre "
                   "Nextcloud et envoie le lien au client, qui rejoint depuis son navigateur."))
    site = "https://nextcloud.com/talk/"
    aide = (gettext_lazy("Rien à saisir : le PSA crée les salles avec son compte de service Nextcloud, celui des dossiers "
            "clients et de l'agenda. L'application Talk doit être installée sur ce Nextcloud. Chaque visio est une "
            "salle publique : toute personne qui a le lien peut entrer, donnez-le seulement au client concerné."))

    @property
    def champs(self):
        return self.champs_communs

    def _acces(self):
        base = (settings.NEXTCLOUD_URL or "").rstrip("/")
        if not (base and settings.NEXTCLOUD_UTILISATEUR and settings.NEXTCLOUD_MOT_DE_PASSE):
            raise ErreurConfiguration(_("Le compte de service Nextcloud du PSA n'est pas réglé sur ce serveur "
                                      "(NEXTCLOUD_URL, NEXTCLOUD_UTILISATEUR, NEXTCLOUD_MOT_DE_PASSE)."))
        return base, (settings.NEXTCLOUD_UTILISATEUR, settings.NEXTCLOUD_MOT_DE_PASSE)

    def manquants(self):
        try:
            self._acces()
        except ErreurConfiguration:
            return [_("Compte de service Nextcloud (variables NEXTCLOUD_*)")]
        return super().manquants()

    def creer_reunion(self, sujet, debut=None, duree_min=None):
        base, compte = self._acces()
        reponse = self.requete("POST", f"{base}/ocs/v2.php/apps/spreed/api/v4/room", auth_basique=compte,
                               entetes=ENTETES, json_corps={"roomType": SALLE_PUBLIQUE, "roomName": sujet[:255]})
        jeton = ((reponse.get("ocs") or {}).get("data") or {}).get("token")
        if not jeton:
            raise ErreurConnecteur(_("Nextcloud Talk n'a pas renvoyé de salle."))
        return jeton, f"{base}/call/{jeton}"

    def tester_connexion(self):
        base, compte = self._acces()
        reponse = self.requete("GET", f"{base}/ocs/v2.php/cloud/capabilities", auth_basique=compte, entetes=ENTETES)
        capacites = ((reponse.get("ocs") or {}).get("data") or {}).get("capabilities") or {}
        if "spreed" not in capacites:
            raise ErreurConnecteur("L'application Talk n'est pas installée sur ce Nextcloud (ou pas ouverte au "
                                   f"compte {compte[0]}).")
        return (_("Connecté à %(serveur)s : Talk est disponible pour le compte %(compte)s.") % {"serveur": base.split('//')[-1], "compte": compte[0]})
