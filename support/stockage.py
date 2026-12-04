"""Stockage des pièces jointes du support dans le dossier Nextcloud du client.

Chemin : <dossier du client>/Espace client/Support/ASK-0001/<fichier>, à part des
documents internes. Sans réglage NEXTCLOUD_URL (essai local, tests), les fichiers
restent dans MEDIA_ROOT avec la même arborescence.
"""
import posixpath
from io import BytesIO
from urllib.error import HTTPError
from urllib.parse import quote
from urllib.request import Request, urlopen
import base64

from django.conf import settings
from django.core.files.base import File
from django.core.files.storage import Storage, default_storage
from django.utils.deconstruct import deconstructible
from django.utils.text import get_valid_filename
from django.utils.translation import gettext as _


def chemin_piece_jointe(instance, nom_fichier):
    ticket = instance.message.ticket
    if ticket.client_id and ticket.client.dossier_nextcloud:
        base = ticket.client.dossier_nextcloud.rstrip("/")
    else:
        base = f"{settings.NEXTCLOUD_RACINE_CLIENTS}/_A QUALIFIER"
    return f"{base}/Espace client/Support/{ticket.reference}/{get_valid_filename(nom_fichier)}"


def chemin_du_compte(nom):
    """Chemin tel que le voit le compte de service.

    Les fiches gardent le chemin de l'arborescence complète (par ex. SOCIETE/CLIENTS/<code>/).
    Un dossier partagé apparaît à la racine du compte qui le reçoit (CLIENTS/<code>/) :
    NEXTCLOUD_RACINE_COMPTE dit sous quel nom le compte de service voit la racine des clients.
    """
    nom = nom.strip("/")
    racine = settings.NEXTCLOUD_RACINE_CLIENTS.strip("/")
    vue = settings.NEXTCLOUD_RACINE_COMPTE.strip("/")
    if vue != racine and (nom == racine or nom.startswith(racine + "/")):
        return (vue + nom[len(racine):]).strip("/")
    return nom


@deconstructible
class NextcloudStorage(Storage):
    """Stockage WebDAV minimal (sans dépendance) vers Nextcloud."""

    def __init__(self, url=None, utilisateur=None, mot_de_passe=None, timeout=30):
        self.url = (url or settings.NEXTCLOUD_URL).rstrip("/")
        self.utilisateur = utilisateur or settings.NEXTCLOUD_UTILISATEUR
        self.mot_de_passe = mot_de_passe or settings.NEXTCLOUD_MOT_DE_PASSE
        self.timeout = timeout

    def _url(self, nom, deja_traduit=False):
        racine = f"{self.url}/remote.php/dav/files/{quote(self.utilisateur)}"
        return f"{racine}/{quote(nom.strip('/') if deja_traduit else chemin_du_compte(nom))}"

    def _requete(self, methode, nom, donnees=None, en_tetes=None, deja_traduit=False):
        jeton = base64.b64encode(f"{self.utilisateur}:{self.mot_de_passe}".encode()).decode()
        req = Request(self._url(nom, deja_traduit), data=donnees, method=methode,
                      headers={"Authorization": f"Basic {jeton}", **(en_tetes or {})})
        return urlopen(req, timeout=self.timeout)  # noqa: S310 (URL fixée par les réglages)

    def _creer_dossiers(self, nom):
        # On part du chemin vu par le compte : jamais de dossier parent créé chez lui par erreur.
        dossier = posixpath.dirname(chemin_du_compte(nom))
        chemin = ""
        for partie in dossier.split("/"):
            chemin = f"{chemin}/{partie}" if chemin else partie
            try:
                self._requete("MKCOL", chemin, deja_traduit=True).close()
            except HTTPError as e:
                if e.code != 405:  # 405 : le dossier existe déjà
                    raise

    def _save(self, nom, contenu):
        self._creer_dossiers(nom)
        contenu.seek(0)
        self._requete("PUT", nom, contenu.read()).close()
        return nom

    def _open(self, nom, mode="rb"):
        with self._requete("GET", nom) as r:
            return File(BytesIO(r.read()), name=posixpath.basename(nom))

    def exists(self, nom):
        try:
            self._requete("HEAD", nom).close()
            return True
        except HTTPError as e:
            if e.code == 404:
                return False
            raise

    def delete(self, nom):
        try:
            self._requete("DELETE", nom).close()
        except HTTPError as e:
            if e.code != 404:
                raise

    def dossier_existe(self, nom):
        try:
            self._requete("PROPFIND", nom, en_tetes={"Depth": "0"}).close()
            return True
        except HTTPError as e:
            if e.code == 404:
                return False
            raise

    def deplacer(self, source, destination):
        """Renomme un fichier ou un dossier (WebDAV MOVE), sans écraser la destination."""
        self._creer_dossiers(destination)
        self._requete("MOVE", source, en_tetes={
            "Destination": self._url(destination), "Overwrite": "F"}).close()

    def size(self, nom):
        with self._requete("HEAD", nom) as r:
            return int(r.headers.get("Content-Length") or 0)

    def url(self, nom):
        raise NotImplementedError(_("Les pièces jointes se téléchargent par le CRM ou le portail (accès contrôlé)."))


def stockage_pieces_jointes():
    if getattr(settings, "NEXTCLOUD_URL", ""):
        return NextcloudStorage()
    return default_storage
