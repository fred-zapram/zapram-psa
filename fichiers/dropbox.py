"""Dropbox : API HTTP v2, application Dropbox à accès « App folder » ou « Full Dropbox ».

Accès : clé et secret de l'application, et un jeton de renouvellement (refresh token, hors ligne)
obtenu une fois avec le compte de service. Le PSA en tire des jetons d'accès de quatre heures.
DROPBOX_DOSSIER place la racine des clients dans un dossier du Dropbox (vide : racine).
"""
import json

from django.conf import settings
from django.utils.deconstruct import deconstructible

from .api import ErreurServeurFichiers, JetonEnCache, StockageAPI, http, http_json
from django.utils.translation import gettext as _

API = "https://api.dropboxapi.com/2"
CONTENU = "https://content.dropboxapi.com/2"


def _arg(valeurs):
    """En-tête Dropbox-API-Arg : JSON en ASCII (les accents passent en \\uXXXX)."""
    return json.dumps(valeurs, ensure_ascii=True)


@deconstructible
class DropboxStorage(StockageAPI):
    nom_serveur = "Dropbox"
    cree_les_parents = True  # files/upload crée les dossiers manquants

    def __init__(self, cle=None, secret=None, jeton_renouvellement=None, dossier=None, timeout=120):
        super().__init__(settings.DROPBOX_DOSSIER if dossier is None else dossier, timeout)
        self.cle = cle or settings.DROPBOX_CLE_APP
        self.secret = secret or settings.DROPBOX_SECRET_APP
        self.jeton_renouvellement = jeton_renouvellement or settings.DROPBOX_JETON_RENOUVELLEMENT
        self.jeton = JetonEnCache(self._renouveler)

    def _renouveler(self):
        r = http_json("POST", "https://api.dropboxapi.com/oauth2/token", timeout=self.timeout, formulaire={
            "grant_type": "refresh_token", "refresh_token": self.jeton_renouvellement,
            "client_id": self.cle, "client_secret": self.secret})
        return r["access_token"], r.get("expires_in")

    @staticmethod
    def _chemin(chemin):
        return "/" + chemin.strip("/") if chemin.strip("/") else ""

    def _rpc(self, route, valeurs):
        return http_json("POST", f"{API}/{route}", jeton=self.jeton(), json_corps=valeurs, timeout=self.timeout)

    def ecrire(self, chemin, octets):
        http("POST", f"{CONTENU}/files/upload", jeton=self.jeton(), corps=octets, timeout=self.timeout, entetes={
            "Content-Type": "application/octet-stream",
            "Dropbox-API-Arg": _arg({"path": self._chemin(chemin), "mode": "overwrite", "mute": True})})

    def lire(self, chemin):
        _, _, contenu = http("POST", f"{CONTENU}/files/download", jeton=self.jeton(), timeout=self.timeout,
                             entetes={"Dropbox-API-Arg": _arg({"path": self._chemin(chemin)})})
        return contenu

    def infos(self, chemin):
        if not self._chemin(chemin):
            return {"dossier": True, "taille": 0}
        try:
            r = self._rpc("files/get_metadata", {"path": self._chemin(chemin)})
        except ErreurServeurFichiers as e:
            if e.code == 409 and "not_found" in str(e):
                return None
            raise
        return {"dossier": r.get(".tag") == "folder", "taille": int(r.get("size") or 0)}

    def supprimer(self, chemin):
        try:
            self._rpc("files/delete_v2", {"path": self._chemin(chemin)})
        except ErreurServeurFichiers as e:
            if not (e.code == 409 and "not_found" in str(e)):
                raise

    def renommer(self, source, destination):
        self._rpc("files/move_v2", {"from_path": self._chemin(source), "to_path": self._chemin(destination),
                                    "autorename": False})

    def creer_dossier(self, chemin):
        try:
            self._rpc("files/create_folder_v2", {"path": self._chemin(chemin), "autorename": False})
        except ErreurServeurFichiers as e:
            if not (e.code == 409 and "conflict" in str(e)):
                raise

    def tester_acces(self):
        compte = self._rpc("users/get_current_account", None)
        return (_("Connecté au Dropbox de %(compte)s.") % {"compte": compte.get('email') or (compte.get('name') or {}).get('display_name', '?')})
