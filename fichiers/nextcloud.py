"""Nextcloud : WebDAV du compte de service (remote.php/dav/files/<compte>)."""
from urllib.parse import quote

from django.conf import settings
from django.utils.deconstruct import deconstructible

from .webdav import StockageWebDAV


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
class NextcloudStorage(StockageWebDAV):
    nom_serveur = "Nextcloud"

    def __init__(self, url=None, utilisateur=None, mot_de_passe=None, timeout=30):
        super().__init__(utilisateur or settings.NEXTCLOUD_UTILISATEUR,
                         mot_de_passe or settings.NEXTCLOUD_MOT_DE_PASSE, timeout)
        self.url = (url or settings.NEXTCLOUD_URL).rstrip("/")

    def racine_dav(self):
        return f"{self.url}/remote.php/dav/files/{quote(self.utilisateur)}"

    def traduire(self, nom):
        return chemin_du_compte(nom)
