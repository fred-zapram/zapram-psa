"""Serveur de fichiers du PSA, choisi à l'installation.

Pièces jointes du support, annexes des devis, PDF signés, documentation : tout va dans le dossier
du client sur UN serveur de fichiers, choisi par la variable d'environnement SERVEUR_FICHIERS :

    nextcloud     Nextcloud (WebDAV), variables NEXTCLOUD_*
    kdrive        kDrive d'Infomaniak (WebDAV), variables KDRIVE_*
    dropbox       Dropbox (API v2), variables DROPBOX_*
    smb           NAS Synology ou autre partage SMB, variables SMB_*
    google_drive  drive partagé Google (API Drive v3), variables GOOGLE_DRIVE_*
    onedrive      OneDrive ou SharePoint (Microsoft Graph), variables ONEDRIVE_*
    local         dossier MEDIA_ROOT du serveur (essais, tests)

Sans SERVEUR_FICHIERS, le PSA garde son ancien comportement : Nextcloud si NEXTCLOUD_URL est
renseigné, sinon le dossier local. Chaque fournisseur est une classe de stockage Django qui ajoute
au contrat habituel (save, open, exists, delete, size) : dossier_existe(nom), deplacer(source,
destination) et tester() (message « Connecté à … » ou exception). Ajouter un fournisseur : une
classe dans ce paquet et une ligne dans FOURNISSEURS.
"""
from dataclasses import dataclass

from django.conf import settings
from django.core.files.storage import Storage
from django.utils.deconstruct import deconstructible
from django.utils.module_loading import import_string
from django.utils.translation import gettext as _, gettext_lazy

LOCAL = "local"


@dataclass(frozen=True)
class Fournisseur:
    code: str
    nom: str
    editeur: str
    classe: str              # classe de stockage, chemin pointé
    variables: tuple = ()    # variables d'environnement obligatoires (non secrètes)
    secrets: tuple = ()      # variables secrètes obligatoires
    facultatives: tuple = () # variables facultatives, pour l'aide
    un_parmi: tuple = ()     # au moins une de ces variables
    site: str = ""
    aide: str = ""


FOURNISSEURS = {f.code: f for f in (
    Fournisseur(
        "nextcloud", "Nextcloud", "Nextcloud", "fichiers.nextcloud.NextcloudStorage",
        variables=("NEXTCLOUD_URL", "NEXTCLOUD_UTILISATEUR"), secrets=("NEXTCLOUD_MOT_DE_PASSE",),
        facultatives=("NEXTCLOUD_RACINE_CLIENTS", "NEXTCLOUD_RACINE_COMPTE"), site="https://nextcloud.com",
        aide=gettext_lazy("Compte de service Nextcloud avec un mot de passe d'application (Paramètres personnels › Sécurité). "
             "Si le dossier des clients est partagé avec ce compte, NEXTCLOUD_RACINE_COMPTE dit sous quel nom il "
             "le voit.")),
    Fournisseur(
        "kdrive", "kDrive", "Infomaniak", "fichiers.kdrive.KDriveStorage",
        variables=("KDRIVE_ID", "KDRIVE_UTILISATEUR"), secrets=("KDRIVE_MOT_DE_PASSE",),
        facultatives=("KDRIVE_DOSSIER", "NEXTCLOUD_RACINE_CLIENTS"), site="https://www.infomaniak.com/fr/ksuite/kdrive",
        aide=gettext_lazy("Accès WebDAV de kDrive (pas disponible avec kSuite Free, kSuite Standard ni my kSuite). KDRIVE_ID : "
             "le nombre qui suit « /drive/ » dans l'adresse de kDrive. KDRIVE_UTILISATEUR : l'adresse e-mail du "
             "compte Infomaniak. KDRIVE_MOT_DE_PASSE : un mot de passe d'application (obligatoire si la double "
             "authentification est active). KDRIVE_DOSSIER : dossier du kDrive où se trouve la racine des clients "
             "(par ex. « Common documents »), vide pour la racine.")),
    Fournisseur(
        "dropbox", "Dropbox", "Dropbox", "fichiers.dropbox.DropboxStorage",
        variables=("DROPBOX_CLE_APP",), secrets=("DROPBOX_SECRET_APP", "DROPBOX_JETON_RENOUVELLEMENT"),
        facultatives=("DROPBOX_DOSSIER",), site="https://www.dropbox.com/developers",
        aide=gettext_lazy("Créez une application sur dropbox.com/developers (accès « App folder » conseillé, permissions "
             "files.metadata.read/write, files.content.read/write, account_info.read). DROPBOX_CLE_APP : App key ; "
             "DROPBOX_SECRET_APP : App secret ; DROPBOX_JETON_RENOUVELLEMENT : refresh token obtenu une fois avec "
             "le compte de service (autorisation avec token_access_type=offline). DROPBOX_DOSSIER : dossier qui "
             "contient la racine des clients, vide pour la racine.")),
    Fournisseur(
        "smb", gettext_lazy("NAS (partage SMB)"), "Synology, QNAP, Windows", "fichiers.smb.SMBStorage",
        variables=("SMB_SERVEUR", "SMB_PARTAGE", "SMB_UTILISATEUR"), secrets=("SMB_MOT_DE_PASSE",),
        facultatives=("SMB_DOSSIER", "SMB_PORT", "SMB_CHIFFREMENT"), site="https://kb.synology.com/fr-fr/DSM/help/DSM/AdminCenter/file_winmacnfs_win",
        aide=gettext_lazy("Sur le Synology : Panneau de configuration › Services de fichiers › SMB activé (SMB 3 minimum conseillé), "
             "un compte dédié avec lecture/écriture sur le dossier partagé. Le PSA doit joindre le NAS sur le port "
             "445 (réseau local, VPN ou tunnel). SMB_SERVEUR : nom ou adresse du NAS ; SMB_PARTAGE : nom du dossier "
             "partagé ; SMB_DOSSIER : sous-dossier qui contient la racine des clients. Chiffrement SMB 3 exigé "
             "(SMB_CHIFFREMENT=0 pour l'autoriser en clair sur un réseau de confiance).")),
    Fournisseur(
        "google_drive", "Google Drive", "Google", "fichiers.google_drive.GoogleDriveStorage",
        variables=("GOOGLE_DRIVE_ID",), secrets=("GOOGLE_DRIVE_CLE_JSON",), facultatives=("GOOGLE_DRIVE_DOSSIER",),
        site="https://developers.google.com/drive",
        aide=gettext_lazy("Dans Google Cloud : un projet avec l'API Google Drive, un compte de service et sa clé JSON "
             "(GOOGLE_DRIVE_CLE_JSON, le contenu du fichier). Un compte de service n'a pas d'espace : créez un drive "
             "partagé (Google Workspace), ajoutez-y l'adresse du compte de service comme « Gestionnaire de "
             "contenu », et mettez son ID (fin de l'adresse du drive) dans GOOGLE_DRIVE_ID. Les fichiers supprimés "
             "vont dans la corbeille du drive partagé.")),
    Fournisseur(
        "onedrive", "OneDrive / SharePoint", "Microsoft", "fichiers.onedrive.OneDriveStorage",
        variables=("ONEDRIVE_LOCATAIRE", "ONEDRIVE_CLIENT_ID"), secrets=("ONEDRIVE_SECRET_CLIENT",),
        facultatives=("ONEDRIVE_DOSSIER",), un_parmi=("ONEDRIVE_UTILISATEUR", "ONEDRIVE_LECTEUR"),
        site="https://learn.microsoft.com/graph/onedrive-concept-overview",
        aide=gettext_lazy("Dans Entra ID : inscrivez une application, donnez-lui la permission d'application Microsoft Graph "
             "Files.ReadWrite.All (consentement administrateur) et créez un secret client. ONEDRIVE_LOCATAIRE : ID "
             "du locataire ; ONEDRIVE_CLIENT_ID : ID de l'application ; ONEDRIVE_SECRET_CLIENT : le secret. Lecteur : "
             "le OneDrive d'un compte (ONEDRIVE_UTILISATEUR, ex. psa@exemple.fr) ou une bibliothèque SharePoint "
             "(ONEDRIVE_LECTEUR, son ID de lecteur). ONEDRIVE_DOSSIER : dossier qui contient la racine des clients.")),
)}


def variables_manquantes(f):
    """Variables obligatoires du fournisseur absentes des réglages et de l'environnement."""
    import os

    def present(v):
        return bool(getattr(settings, v, "") or os.environ.get(v, "").strip())

    manque = [v for v in (*f.variables, *f.secrets) if not present(v)]
    if f.un_parmi and not any(present(v) for v in f.un_parmi):
        manque.append(" ou ".join(f.un_parmi))
    return manque


def _choix_assistant():
    """Choix de l'étape « Fichiers » de l'assistant d'installation (app « installation »), s'il existe."""
    try:
        from installation.technos import choix
    except ImportError:
        return ""
    try:
        code = choix("fichiers") or ""
    except Exception:  # noqa: BLE001 (base pas encore prête : démarrage, migrations)
        return ""
    return LOCAL if code == "aucun" else code


def code_serveur():
    """Code du serveur de fichiers choisi : un code de FOURNISSEURS, ou « local ».

    Ordre : SERVEUR_FICHIERS (environnement), puis le choix de l'assistant d'installation, puis
    Nextcloud si NEXTCLOUD_URL est renseigné, sinon le dossier local.
    """
    code = (getattr(settings, "SERVEUR_FICHIERS", "") or "").strip().lower()
    if code:
        return code
    code = _choix_assistant()
    if code:
        return code
    return "nextcloud" if getattr(settings, "NEXTCLOUD_URL", "") else LOCAL


def fournisseur():
    """Fournisseur choisi, ou None pour le dossier local."""
    return FOURNISSEURS.get(code_serveur())


def distant():
    """Les fichiers vont-ils sur un serveur de fichiers (et non dans le dossier local) ?"""
    return code_serveur() != LOCAL


def nom_serveur():
    """Nom à afficher dans les messages : « Nextcloud », « kDrive » ou « le serveur »."""
    f = fournisseur()
    return f.nom if f else _("le serveur")


def stockage():
    """Stockage du serveur choisi (instance neuve, réglages lus maintenant)."""
    code = code_serveur()
    if code == LOCAL:
        from .local import StockageLocal
        return StockageLocal()
    f = FOURNISSEURS.get(code)
    if f is None:
        raise ValueError(_("SERVEUR_FICHIERS=%(code)s inconnu. Valeurs possibles : %(valeurs)s.")
                         % {"code": code, "valeurs": ", ".join([*FOURNISSEURS, LOCAL])})
    return import_string(f.classe)()


@deconstructible
class StockageChoisi(Storage):
    """Stockage des champs fichier : suit le serveur choisi au moment de chaque opération.

    Django crée le stockage d'un FileField au chargement des modèles, avant que la base (et donc le
    choix de l'assistant d'installation) soit lisible : celui-ci délègue chaque appel à stockage().
    """

    def _cible(self):
        return stockage()

    def _save(self, nom, contenu):
        return self._cible()._save(nom, contenu)

    def _open(self, nom, mode="rb"):
        return self._cible()._open(nom, mode)

    def exists(self, nom):
        return self._cible().exists(nom)

    def delete(self, nom):
        return self._cible().delete(nom)

    def size(self, nom):
        return self._cible().size(nom)

    def url(self, nom):
        return self._cible().url(nom)

    def path(self, nom):
        return self._cible().path(nom)

    def listdir(self, chemin):
        return self._cible().listdir(chemin)

    def get_available_name(self, nom, max_length=None):
        return self._cible().get_available_name(nom, max_length)

    def __getattr__(self, attribut):
        if attribut.startswith("__"):
            raise AttributeError(attribut)
        return getattr(self._cible(), attribut)


def stockage_distant():
    """Stockage du serveur de fichiers, ou None si les fichiers restent en local."""
    return stockage() if distant() else None
