"""Google Drive : API Drive v3, compte de service Google Cloud, dans un drive partagé.

Un compte de service n'a pas d'espace à lui : les fichiers vont dans un drive partagé (Google
Workspace) dont il est membre avec le rôle « Gestionnaire de contenu ». Accès : la clé JSON du compte
de service (GOOGLE_DRIVE_CLE_JSON, secret) et l'ID du drive partagé (GOOGLE_DRIVE_ID, la fin de
l'adresse du drive). GOOGLE_DRIVE_DOSSIER place la racine des clients dans un dossier (vide : racine).

Drive range les fichiers par identifiant, pas par chemin : le stockage retrouve chaque élément en
descendant l'arborescence par les noms, et garde les identifiants des dossiers déjà vus.
"""
import json
import time
import uuid

from django.conf import settings
from django.utils.deconstruct import deconstructible

from .api import ErreurServeurFichiers, JetonEnCache, StockageAPI, http, http_json
from django.utils.translation import gettext as _, gettext_lazy

API = "https://www.googleapis.com/drive/v3"
ENVOI = "https://www.googleapis.com/upload/drive/v3/files"
DOSSIER = "application/vnd.google-apps.folder"
COMMUN = {"supportsAllDrives": "true"}


def _q(texte):
    return texte.replace("\\", "\\\\").replace("'", "\\'")


@deconstructible
class GoogleDriveStorage(StockageAPI):
    nom_serveur = "Google Drive"

    def __init__(self, cle_json=None, id_drive=None, dossier=None, timeout=120):
        super().__init__(settings.GOOGLE_DRIVE_DOSSIER if dossier is None else dossier, timeout)
        self.cle_json = cle_json or settings.GOOGLE_DRIVE_CLE_JSON
        self.id_drive = id_drive or settings.GOOGLE_DRIVE_ID
        self.jeton = JetonEnCache(self._renouveler)
        self._ids = {"": self.id_drive}

    def _renouveler(self):
        import jwt  # PyJWT, déjà là pour la connexion OpenID Connect
        cle = json.loads(self.cle_json)
        maintenant = int(time.time())
        assertion = jwt.encode({
            "iss": cle["client_email"], "scope": "https://www.googleapis.com/auth/drive",
            "aud": cle.get("token_uri") or "https://oauth2.googleapis.com/token",
            "iat": maintenant, "exp": maintenant + 3600}, cle["private_key"], algorithm="RS256")
        r = http_json("POST", cle.get("token_uri") or "https://oauth2.googleapis.com/token", timeout=self.timeout,
                      formulaire={"grant_type": "urn:ietf:params:oauth:grant-type:jwt-bearer", "assertion": assertion})
        return r["access_token"], r.get("expires_in")

    def _get(self, url, **params):
        from urllib.parse import urlencode
        return http_json("GET", f"{url}?{urlencode({**COMMUN, **params})}", jeton=self.jeton(), timeout=self.timeout)

    def _enfant(self, id_parent, nom):
        r = self._get(f"{API}/files", q=f"'{id_parent}' in parents and name = '{_q(nom)}' and trashed = false",
                      corpora="drive", driveId=self.id_drive, includeItemsFromAllDrives="true",
                      fields="files(id,mimeType,size)", pageSize=2)
        fichiers = r.get("files") or []
        return fichiers[0] if fichiers else None

    def _trouver(self, chemin):
        """{"id", "mimeType", "size"} de l'élément, ou None."""
        chemin = chemin.strip("/")
        if not chemin:
            return {"id": self.id_drive, "mimeType": DOSSIER}
        parent, _, nom = chemin.rpartition("/")
        id_parent = self._ids.get(parent)
        if id_parent is None:
            p = self._trouver(parent)
            if p is None or p["mimeType"] != DOSSIER:
                return None
            id_parent = p["id"]
        element = self._enfant(id_parent, nom)
        if element and element["mimeType"] == DOSSIER:
            self._ids[chemin] = element["id"]
        return element

    def _exiger(self, chemin):
        element = self._trouver(chemin)
        if element is None:
            raise FileNotFoundError(chemin)
        return element

    def ecrire(self, chemin, octets):
        parent, _, nom = chemin.strip("/").rpartition("/")
        existant = self._trouver(chemin)
        frontiere = uuid.uuid4().hex
        meta = {} if existant else {"name": nom, "parents": [self._exiger(parent)["id"]]}
        corps = (f"--{frontiere}\r\nContent-Type: application/json; charset=UTF-8\r\n\r\n{json.dumps(meta)}\r\n"
                 f"--{frontiere}\r\nContent-Type: application/octet-stream\r\n\r\n").encode() + octets \
            + f"\r\n--{frontiere}--".encode()
        url = f"{ENVOI}/{existant['id']}" if existant else ENVOI
        http("PATCH" if existant else "POST", f"{url}?uploadType=multipart&supportsAllDrives=true", jeton=self.jeton(),
             corps=corps, timeout=self.timeout, entetes={"Content-Type": f"multipart/related; boundary={frontiere}"})

    def lire(self, chemin):
        element = self._exiger(chemin)
        _, _, contenu = http("GET", f"{API}/files/{element['id']}?alt=media&supportsAllDrives=true",
                             jeton=self.jeton(), timeout=self.timeout)
        return contenu

    def infos(self, chemin):
        element = self._trouver(chemin)
        if element is None:
            return None
        return {"dossier": element["mimeType"] == DOSSIER, "taille": int(element.get("size") or 0)}

    def supprimer(self, chemin):
        element = self._trouver(chemin)
        if element is None:
            return
        try:  # vers la corbeille du drive partagé (récupérable 30 jours)
            http("PATCH", f"{API}/files/{element['id']}?supportsAllDrives=true", jeton=self.jeton(),
                 json_corps={"trashed": True}, timeout=self.timeout)
        except ErreurServeurFichiers as e:
            if e.code != 404:
                raise
        self._ids = {k: v for k, v in self._ids.items() if not (k == chemin.strip("/") or k.startswith(chemin.strip("/") + "/"))}

    def renommer(self, source, destination):
        element = self._exiger(source)
        ancien_parent = self._exiger(source.strip("/").rpartition("/")[0])["id"]
        parent, _, nom = destination.strip("/").rpartition("/")
        nouveau_parent = self._exiger(parent)["id"]
        http("PATCH", f"{API}/files/{element['id']}?supportsAllDrives=true&addParents={nouveau_parent}"
                      f"&removeParents={ancien_parent}", jeton=self.jeton(), json_corps={"name": nom},
             timeout=self.timeout)
        self._ids = {"": self.id_drive}

    def creer_dossier(self, chemin):
        if self._trouver(chemin):
            return
        parent, _, nom = chemin.strip("/").rpartition("/")
        r = http_json("POST", f"{API}/files?supportsAllDrives=true", jeton=self.jeton(), timeout=self.timeout,
                      json_corps={"name": nom, "mimeType": DOSSIER, "parents": [self._exiger(parent)["id"]]})
        self._ids[chemin.strip("/")] = r["id"]

    def tester_acces(self):
        r = self._get(f"{API}/drives/{self.id_drive}", fields="name")
        return (_("Connecté au drive partagé « %(nom)s ».") % {"nom": r.get('name', '?')})
