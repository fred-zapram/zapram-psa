"""OneDrive et SharePoint : Microsoft Graph, application Entra ID (identifiants client, sans utilisateur).

Application inscrite dans Entra ID avec la permission d'application Files.ReadWrite.All (consentement
administrateur) et un secret client. Le lecteur visé est soit le OneDrive d'un compte
(ONEDRIVE_UTILISATEUR, ex. psa@exemple.fr), soit un lecteur précis (ONEDRIVE_LECTEUR : ID d'une
bibliothèque SharePoint). ONEDRIVE_DOSSIER place la racine des clients dans un dossier (vide : racine).
"""
from urllib.parse import quote

from django.conf import settings
from django.utils.deconstruct import deconstructible

from .api import ErreurServeurFichiers, JetonEnCache, StockageAPI, http, http_json
from django.utils.translation import gettext as _

GRAPH = "https://graph.microsoft.com/v1.0"


@deconstructible
class OneDriveStorage(StockageAPI):
    nom_serveur = "OneDrive"

    def __init__(self, locataire=None, client_id=None, secret=None, lecteur=None, utilisateur=None, dossier=None,
                 timeout=120):
        super().__init__(settings.ONEDRIVE_DOSSIER if dossier is None else dossier, timeout)
        self.locataire = locataire or settings.ONEDRIVE_LOCATAIRE
        self.client_id = client_id or settings.ONEDRIVE_CLIENT_ID
        self.secret = secret or settings.ONEDRIVE_SECRET_CLIENT
        self.lecteur = lecteur or settings.ONEDRIVE_LECTEUR
        self.utilisateur = utilisateur or settings.ONEDRIVE_UTILISATEUR
        self.jeton = JetonEnCache(self._renouveler)

    def _renouveler(self):
        r = http_json("POST", f"https://login.microsoftonline.com/{quote(self.locataire)}/oauth2/v2.0/token",
                      timeout=self.timeout, formulaire={
                          "grant_type": "client_credentials", "client_id": self.client_id,
                          "client_secret": self.secret, "scope": "https://graph.microsoft.com/.default"})
        return r["access_token"], r.get("expires_in")

    def _racine(self):
        if self.lecteur:
            return f"{GRAPH}/drives/{quote(self.lecteur)}"
        return f"{GRAPH}/users/{quote(self.utilisateur)}/drive"

    def _element(self, chemin, suite=""):
        """Adresse d'un élément par son chemin (racine : /root)."""
        chemin = chemin.strip("/")
        if not chemin:
            return f"{self._racine()}/root{('/' + suite) if suite else ''}"
        return f"{self._racine()}/root:/{quote(chemin)}:{('/' + suite) if suite else ''}"

    def _appel(self, methode, url, **kwargs):
        return http_json(methode, url, jeton=self.jeton(), timeout=self.timeout, **kwargs)

    def ecrire(self, chemin, octets):
        if len(octets) <= 4 * 1024 * 1024:
            http("PUT", self._element(chemin, "content"), jeton=self.jeton(), corps=octets, timeout=self.timeout,
                 entetes={"Content-Type": "application/octet-stream"})
            return
        # Au-delà de 4 Mo : session d'envoi, par morceaux multiples de 320 Kio.
        session = self._appel("POST", self._element(chemin, "createUploadSession"),
                              json_corps={"item": {"@microsoft.graph.conflictBehavior": "replace"}})
        morceau, total = 320 * 1024 * 20, len(octets)
        for debut in range(0, total, morceau):
            bout = octets[debut:debut + morceau]
            http("PUT", session["uploadUrl"], corps=bout, timeout=self.timeout, entetes={
                "Content-Range": f"bytes {debut}-{debut + len(bout) - 1}/{total}"})

    def lire(self, chemin):
        _, _, contenu = http("GET", self._element(chemin, "content"), jeton=self.jeton(), timeout=self.timeout)
        return contenu

    def infos(self, chemin):
        try:
            r = self._appel("GET", self._element(chemin))
        except ErreurServeurFichiers as e:
            if e.code == 404:
                return None
            raise
        return {"dossier": "folder" in r, "taille": int(r.get("size") or 0)}

    def supprimer(self, chemin):
        try:
            http("DELETE", self._element(chemin), jeton=self.jeton(), timeout=self.timeout)
        except ErreurServeurFichiers as e:
            if e.code != 404:
                raise

    def renommer(self, source, destination):
        parent, nom = destination.rsplit("/", 1) if "/" in destination else ("", destination)
        cible = self._appel("GET", self._element(parent))
        self._appel("PATCH", self._element(source) + "?@microsoft.graph.conflictBehavior=fail",
                    json_corps={"name": nom, "parentReference": {"id": cible["id"]}})

    def creer_dossier(self, chemin):
        parent, nom = chemin.rsplit("/", 1) if "/" in chemin else ("", chemin)
        try:
            self._appel("POST", self._element(parent, "children"), json_corps={
                "name": nom, "folder": {}, "@microsoft.graph.conflictBehavior": "fail"})
        except ErreurServeurFichiers as e:
            if e.code != 409:
                raise

    def tester_acces(self):
        r = self._appel("GET", self._racine())
        proprietaire = ((r.get("owner") or {}).get("user") or (r.get("owner") or {}).get("group") or {})
        return (_("Connecté au lecteur « %(nom)s » (%(proprietaire)s).") % {"nom": r.get('name', '?'), "proprietaire": proprietaire.get('displayName', '?')})
