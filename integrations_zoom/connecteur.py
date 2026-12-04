"""Connecteur Zoom : réunions créées par l'API v2 avec une application « Server-to-Server OAuth ».

Jeton d'accès d'une heure (POST https://zoom.us/oauth/token, grant_type=account_credentials), gardé en
cache mémoire, jamais en base. Le PSA ne fait que créer des réunions.
"""
from datetime import timezone as tz
from urllib.parse import quote

from django.core.cache import cache

from integrations.base import Champ, ErreurConnecteur, Secret
from integrations.registre import enregistrer
from visio.outils import ConnecteurVisio
from django.utils.translation import gettext_lazy as _
from django.utils.translation import gettext_lazy

URL_JETON = "https://zoom.us/oauth/token"
URL_API = "https://api.zoom.us/v2"
CLE_CACHE = "integrations:zoom:jeton_acces"
DROIT_REUNION = "meeting:write"
REUNION_IMMEDIATE, REUNION_PLANIFIEE = 1, 2


@enregistrer
class Zoom(ConnecteurVisio):
    code = "zoom"
    nom = "Zoom"
    editeur = "Zoom"
    description = (_("Bouton « Lancer une visio » sur les tickets et les rendez-vous : crée une réunion Zoom et "
                   "envoie le lien au client."))
    site = "https://zoom.us"
    aide = (gettext_lazy("Sur marketplace.zoom.us : Develop › Build App › Server-to-Server OAuth. Donnez à l'application le droit "
            "de créer des réunions (meeting:write:meeting:admin), puis activez-la. L'Account ID et le Client ID se "
            "saisissent ci-dessous ; le Client Secret va dans le coffre puis dans les secrets du serveur, jamais ici."))
    secrets = (Secret("client_secret", gettext_lazy("Client Secret")),)

    @property
    def champs(self):
        return (
            Champ("account_id", _("Account ID"), obligatoire=True),
            Champ("client_id", _("Client ID"), obligatoire=True),
            Champ("utilisateur", _("Compte Zoom qui organise les réunions"), defaut="me",
                  aide=_("Adresse mail du compte Zoom organisateur. « me » ne convient que si l'application "
                       "appartient à ce compte.")),
            Champ("duree", _("Durée prévue d'une visio de ticket (minutes)"), type="nombre", defaut="30"),
            *self.champs_communs)

    def _demander_jeton(self):
        reponse = self.requete("POST", URL_JETON, auth_basique=(self.reglage("client_id"), self.secret("client_secret")),
                               donnees={"grant_type": "account_credentials", "account_id": self.reglage("account_id")})
        if not reponse.get("access_token"):
            raise ErreurConnecteur(_("Zoom n'a pas renvoyé de jeton d'accès : identifiants de l'application à vérifier."))
        return reponse

    def jeton_acces(self):
        jeton = cache.get(CLE_CACHE)
        if jeton:
            return jeton
        reponse = self._demander_jeton()
        try:
            duree = int(reponse.get("expires_in") or 3600)
        except (TypeError, ValueError):
            duree = 3600
        cache.set(CLE_CACHE, reponse["access_token"], max(60, duree - 300))
        return reponse["access_token"]

    def _duree(self):
        try:
            return max(15, int(self.reglage("duree") or 30))
        except (TypeError, ValueError):
            return 30

    def creer_reunion(self, sujet, debut=None, duree_min=None):
        corps = {"topic": sujet[:200], "type": REUNION_PLANIFIEE if debut else REUNION_IMMEDIATE,
                 "duration": duree_min or self._duree(), "timezone": "Europe/Paris"}
        if debut:
            corps["start_time"] = debut.astimezone(tz.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
        organisateur = quote(str(self.reglage("utilisateur") or "me"), safe="@")
        url = f"{URL_API}/users/{organisateur}/meetings"
        try:
            reponse = self.requete("POST", url, jeton=self.jeton_acces(), json_corps=corps)
        except ErreurConnecteur as e:
            if "(401)" not in str(e):
                raise
            cache.delete(CLE_CACHE)  # jeton expiré ou révoqué : un seul nouvel essai
            reponse = self.requete("POST", url, jeton=self.jeton_acces(), json_corps=corps)
        if not reponse.get("join_url"):
            raise ErreurConnecteur(_("Zoom n'a pas renvoyé de lien de réunion."))
        return str(reponse.get("id") or ""), reponse["join_url"]

    def tester_connexion(self):
        cache.delete(CLE_CACHE)
        droits = str(self._demander_jeton().get("scope") or "")
        if DROIT_REUNION not in droits:
            return False, (_("Connecté à Zoom, mais l'application n'a pas le droit de créer des réunions : "
                           "ajoutez meeting:write:meeting:admin dans ses « Scopes »."))
        return _("Connecté à Zoom : l'application peut créer des réunions.")
