"""Serveur de fichiers du PSA, choisi à l'installation.

Pièces jointes du support, annexes des devis, PDF signés, documentation : tout va dans le dossier
du client sur UN serveur de fichiers, choisi par la variable d'environnement SERVEUR_FICHIERS :

    nextcloud   Nextcloud (WebDAV), variables NEXTCLOUD_*
    kdrive      kDrive d'Infomaniak (WebDAV), variables KDRIVE_*
    local       dossier MEDIA_ROOT du serveur (essais, tests)

Sans SERVEUR_FICHIERS, le PSA garde son ancien comportement : Nextcloud si NEXTCLOUD_URL est
renseigné, sinon le dossier local. Chaque fournisseur est une classe de stockage Django qui ajoute
au contrat habituel (save, open, exists, delete, size) : dossier_existe(nom), deplacer(source,
destination) et tester() (message « Connecté à … » ou exception). Ajouter un fournisseur : une
classe dans ce paquet et une ligne dans FOURNISSEURS.
"""
from dataclasses import dataclass

from django.conf import settings
from django.utils.module_loading import import_string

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
    site: str = ""
    aide: str = ""


FOURNISSEURS = {f.code: f for f in (
    Fournisseur(
        "nextcloud", "Nextcloud", "Nextcloud", "fichiers.nextcloud.NextcloudStorage",
        variables=("NEXTCLOUD_URL", "NEXTCLOUD_UTILISATEUR"), secrets=("NEXTCLOUD_MOT_DE_PASSE",),
        facultatives=("NEXTCLOUD_RACINE_CLIENTS", "NEXTCLOUD_RACINE_COMPTE"), site="https://nextcloud.com",
        aide="Compte de service Nextcloud avec un mot de passe d'application (Paramètres personnels › Sécurité). "
             "Si le dossier des clients est partagé avec ce compte, NEXTCLOUD_RACINE_COMPTE dit sous quel nom il "
             "le voit."),
    Fournisseur(
        "kdrive", "kDrive", "Infomaniak", "fichiers.kdrive.KDriveStorage",
        variables=("KDRIVE_ID", "KDRIVE_UTILISATEUR"), secrets=("KDRIVE_MOT_DE_PASSE",),
        facultatives=("KDRIVE_DOSSIER", "NEXTCLOUD_RACINE_CLIENTS"), site="https://www.infomaniak.com/fr/ksuite/kdrive",
        aide="Accès WebDAV de kDrive (pas disponible avec kSuite Free, kSuite Standard ni my kSuite). KDRIVE_ID : "
             "le nombre qui suit « /drive/ » dans l'adresse de kDrive. KDRIVE_UTILISATEUR : l'adresse e-mail du "
             "compte Infomaniak. KDRIVE_MOT_DE_PASSE : un mot de passe d'application (obligatoire si la double "
             "authentification est active). KDRIVE_DOSSIER : dossier du kDrive où se trouve la racine des clients "
             "(par ex. « Common documents »), vide pour la racine."),
)}


def code_serveur():
    """Code du serveur de fichiers choisi : un code de FOURNISSEURS, ou « local »."""
    code = (getattr(settings, "SERVEUR_FICHIERS", "") or "").strip().lower()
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
    return f.nom if f else "le serveur"


def stockage():
    """Stockage du serveur choisi (instance neuve, réglages lus maintenant)."""
    code = code_serveur()
    if code == LOCAL:
        from .local import StockageLocal
        return StockageLocal()
    f = FOURNISSEURS.get(code)
    if f is None:
        raise ValueError(f"SERVEUR_FICHIERS={code} inconnu. Valeurs possibles : "
                         + ", ".join([*FOURNISSEURS, LOCAL]) + ".")
    return import_string(f.classe)()


def stockage_distant():
    """Stockage du serveur de fichiers, ou None si les fichiers restent en local."""
    return stockage() if distant() else None
