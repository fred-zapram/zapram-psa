"""kDrive d'Infomaniak : accès WebDAV (https://<ID kDrive>.connect.kdrive.infomaniak.com).

Identifiant : adresse e-mail du compte Infomaniak ; mot de passe : mot de passe d'application
(obligatoire avec la double authentification). WebDAV n'existe pas sur kSuite Free, kSuite Standard
ni my kSuite. KDRIVE_DOSSIER place la racine des clients dans un dossier du kDrive (par ex.
« Common documents ») : les fiches gardent le chemin court (CLIENTS/<code>/).
"""
from django.conf import settings
from django.utils.deconstruct import deconstructible

from .webdav import StockageWebDAV


@deconstructible
class KDriveStorage(StockageWebDAV):
    nom_serveur = "kDrive"

    def __init__(self, id_kdrive=None, utilisateur=None, mot_de_passe=None, dossier=None, url=None, timeout=60):
        super().__init__(utilisateur or settings.KDRIVE_UTILISATEUR, mot_de_passe or settings.KDRIVE_MOT_DE_PASSE,
                         timeout)
        self.id_kdrive = str(id_kdrive or settings.KDRIVE_ID).strip()
        self.dossier = (settings.KDRIVE_DOSSIER if dossier is None else dossier).strip("/")
        self.url = (url or settings.KDRIVE_URL or f"https://{self.id_kdrive}.connect.kdrive.infomaniak.com").rstrip("/")

    def racine_dav(self):
        return self.url

    def traduire(self, nom):
        nom = nom.strip("/")
        if not self.dossier:
            return nom
        return f"{self.dossier}/{nom}".strip("/")
