"""Réglages de Zapram PSA.

Tout ce qui change d'une installation à l'autre (société, domaines, adresses, fournisseur
d'identité, intégrations) vient des variables d'environnement. Les valeurs par défaut sont
neutres : une installation de production les déclare (voir .env.exemple), et
`python manage.py check --deploy` signale celles qui manquent.
"""
import os
from pathlib import Path

import dj_database_url

from langues.catalogue import LANGUES

BASE_DIR = Path(__file__).resolve().parent.parent


# Seules les variables du PSA sont concernées (d'autres outils posent aussi des *_FILE).
_PREFIXES_SECRETS = ("DJANGO_", "DATABASE_", "POSTGRES_", "OIDC_", "SUPPORT_", "EMAIL_", "ENVOIS_", "NEXTCLOUD_", "KDRIVE_", "DROPBOX_", "SMB_", "GOOGLE_DRIVE_",
                     "ONEDRIVE_",
                     "INTEGRATION_", "ONEPASSWORD_", "CALDIY_", "PSA_")


def _lire_dossier_secrets(dossier, origine):
    for fichier in sorted(Path(dossier).iterdir()):
        cible = fichier.name.removeprefix("psa.").removesuffix(".txt")
        if fichier.is_file() and cible.startswith(_PREFIXES_SECRETS) and cible.isupper() \
                and not os.environ.get(cible):
            try:
                os.environ[cible] = fichier.read_text(encoding="utf-8").strip()
            except OSError as e:
                raise RuntimeError(f"{origine} : fichier {fichier} illisible ({e.strerror}).") from e


def _lire_secrets_fichiers():
    """Secrets rangés dans des fichiers, un fichier par clé, jamais en clair dans .env.

    - `PSA_SECRETS_DOSSIER=/run/secrets/psa` : chaque fichier `NOM` ou `NOM.txt` de ce dossier
      (par ex. `DJANGO_SECRET_KEY.txt`) donne la variable `NOM` ;
    - identifiants systemd (`ImportCredential=psa.*`, secrets chiffrés sur le disque et déchiffrés
      en mémoire pour le seul service) : chaque `psa.NOM` de `$CREDENTIALS_DIRECTORY` donne `NOM` ;
    - `NOM_FILE=/chemin/fichier` : le PSA lit `NOM` dans ce fichier.
    Une variable `NOM` déjà définie garde la priorité.
    """
    dossier = os.environ.get("PSA_SECRETS_DOSSIER", "").strip()
    if dossier:
        if not Path(dossier).is_dir():
            raise RuntimeError(f"PSA_SECRETS_DOSSIER : dossier {dossier} introuvable.")
        _lire_dossier_secrets(dossier, "PSA_SECRETS_DOSSIER")
    identifiants = os.environ.get("CREDENTIALS_DIRECTORY", "").strip()
    if identifiants and Path(identifiants).is_dir():
        _lire_dossier_secrets(identifiants, "CREDENTIALS_DIRECTORY")
    for nom, chemin in list(os.environ.items()):
        if not nom.endswith("_FILE") or not chemin or not nom.startswith(_PREFIXES_SECRETS):
            continue
        cible = nom[: -len("_FILE")]
        if cible and not os.environ.get(cible):
            try:
                os.environ[cible] = Path(chemin).read_text(encoding="utf-8").strip()
            except OSError as e:
                raise RuntimeError(f"{nom} : fichier {chemin} illisible ({e.strerror}).") from e


_lire_secrets_fichiers()


def env_bool(nom, defaut=False):
    return os.environ.get(nom, str(defaut)).lower() in ("1", "true", "oui", "yes")


def env_liste(nom, defaut=""):
    return [v.strip() for v in os.environ.get(nom, defaut).split(",") if v.strip()]


DEBUG = env_bool("DJANGO_DEBUG", False)

# Options activées à l'installation (liste séparée par des virgules, vide par défaut : tout désactivé).
# Une option absente garde ses tables (migrations toujours appliquées) mais masque écrans et tâches.
# Codes : contrats_recurrents, controle_parc, achats_stock, reprise_dolibarr, pennylane.
PSA_OPTIONS = frozenset(env_liste("PSA_OPTIONS"))
SECRET_KEY = os.environ.get("DJANGO_SECRET_KEY", "")
if not SECRET_KEY:
    if DEBUG:
        SECRET_KEY = "dev-uniquement-ne-pas-utiliser-en-production"
    else:
        raise RuntimeError("DJANGO_SECRET_KEY doit être défini en production.")

# Société qui exploite cette installation : nom affiché dans les e-mails, les devis, le portail.
PSA_SOCIETE_NOM = os.environ.get("PSA_SOCIETE_NOM", "").strip() or "Mon entreprise"

# Thème visuel (couleurs, logos, icône) : « neutre » par défaut, « zapram », ou un thème maison
# rangé dans PSA_THEMES_DOSSIER (voir config/theme.py).
PSA_THEME = os.environ.get("PSA_THEME", "").strip() or "neutre"
PSA_THEMES_DOSSIER = os.environ.get("PSA_THEMES_DOSSIER", "").strip()
# Assistant d'installation (Réglages › Installation) : ouvert aux administrateurs au premier lancement.
# 0 pour une installation entièrement décrite par l'environnement.
PSA_ASSISTANT = env_bool("PSA_ASSISTANT", True)
# Ligne de bas de page du portail client (vide : le nom de la société).
PSA_PORTAIL_PIED = os.environ.get("PSA_PORTAIL_PIED", "").strip()
# Adresse du code source, proposée aux utilisateurs sur la page de connexion et le portail
# (AGPL, article 13). Une version modifiée doit indiquer ici l'adresse de son propre code.
PSA_SOURCE_URL = os.environ.get("PSA_SOURCE_URL", "").strip() or "https://github.com/fred-zapram/zapram-psa"
# Options activées à l'installation (liste séparée par des virgules, vide = aucune) :
# achats_stock, contrats_recurrents, controle_parc, reprise_dolibarr, pennylane.
# Les tables existent toujours ; une option absente masque ses écrans, menus et tâches.
PSA_OPTIONS = frozenset(o.lower() for o in env_liste("PSA_OPTIONS", ""))

# Noms publics de l'application (le premier est l'adresse de l'équipe), sans « https:// ».
ALLOWED_HOSTS = env_liste("DJANGO_ALLOWED_HOSTS", "")
_HOTES_PUBLICS = list(ALLOWED_HOSTS)
if DEBUG:
    ALLOWED_HOSTS += ["localhost", "127.0.0.1"]
# Par défaut : https://<nom> pour chaque nom public.
CSRF_TRUSTED_ORIGINS = env_liste(
    "DJANGO_CSRF_TRUSTED_ORIGINS", ",".join(f"https://{h}" for h in _HOTES_PUBLICS if not h.startswith(".")))

INSTALLED_APPS = [
    "django.contrib.admin",
    "django.contrib.auth",
    "django.contrib.contenttypes",
    "django.contrib.sessions",
    "django.contrib.messages",
    "django.contrib.staticfiles",
    "mozilla_django_oidc",
    "langues",  # en tête : traduit les noms de champs avant le ready() des autres apps
    "clients",
    "commercial",
    "comptes",
    "espace",
    "support",
    "documentation",
    "droits",
    "integrations",
    "catalogue",
    "importation",
    "annexes",
    "commandes",
    "facturation",
    "chrono",
    "envois",
    "projets",
    "parc",
    "prise_en_main",
    "visio",
    "installation",
    "achats",
]
# Connecteurs de la marketplace : chaque dossier integrations_<code>/ à la racine est une app Django,
# ajoutée ici sans rien modifier (voir integrations/README.md).
INSTALLED_APPS += sorted(
    d.name for d in BASE_DIR.iterdir()
    if d.is_dir() and d.name.startswith("integrations_") and (d / "__init__.py").exists())

MIDDLEWARE = [
    "comptes.middleware.SanteMiddleware",
    "django.middleware.security.SecurityMiddleware",
    "whitenoise.middleware.WhiteNoiseMiddleware",
    "django.contrib.sessions.middleware.SessionMiddleware",
    "django.middleware.common.CommonMiddleware",
    "django.middleware.csrf.CsrfViewMiddleware",
    "django.contrib.auth.middleware.AuthenticationMiddleware",
    "langues.middleware.LangueMiddleware",
    "support.middleware.PortailMiddleware",
    "chrono.middleware.PauseEnQuittantMiddleware",
    "droits.middleware.ModulesMiddleware",
    "integrations.middleware.IntegrationsMiddleware",
    "django.contrib.messages.middleware.MessageMiddleware",
    "django.middleware.clickjacking.XFrameOptionsMiddleware",
]

ROOT_URLCONF = "config.urls"

TEMPLATES = [
    {
        "BACKEND": "django.template.backends.django.DjangoTemplates",
        "DIRS": [BASE_DIR / "templates"],
        "APP_DIRS": True,
        "OPTIONS": {
            "context_processors": [
                "django.template.context_processors.request",
                "django.contrib.auth.context_processors.auth",
                "django.contrib.messages.context_processors.messages",
                "django.template.context_processors.i18n",
                "langues.context_processors.langues",
                "comptes.context_processors.oidc",
                "droits.context_processors.modules",
                "espace.context_processors.navigation",
                "support.context_processors.navigation",
                "commandes.context_processors.navigation",
                "projets.context_processors.navigation",
                "chrono.context_processors.chronos",
                "config.theme.contexte",
            ],
        },
    },
]

WSGI_APPLICATION = "config.wsgi.application"

# Base de données : PostgreSQL en production, SQLite en local. Soit DATABASE_URL, soit
# POSTGRES_HOST + POSTGRES_DB + POSTGRES_USER + POSTGRES_PASSWORD (ou POSTGRES_PASSWORD_FILE).
if not os.environ.get("DATABASE_URL") and os.environ.get("POSTGRES_HOST"):
    DATABASES = {"default": {
        "ENGINE": "django.db.backends.postgresql",
        "HOST": os.environ["POSTGRES_HOST"],
        "PORT": os.environ.get("POSTGRES_PORT", "5432"),
        "NAME": os.environ.get("POSTGRES_DB", "psa"),
        "USER": os.environ.get("POSTGRES_USER", "psa"),
        "PASSWORD": os.environ.get("POSTGRES_PASSWORD", ""),
        "CONN_MAX_AGE": 60, "CONN_HEALTH_CHECKS": True,
    }}
else:
    DATABASES = {
        "default": dj_database_url.config(
            default=f"sqlite:///{BASE_DIR / 'db.sqlite3'}", conn_max_age=60, conn_health_checks=True
        )
    }

AUTH_PASSWORD_VALIDATORS = [
    {"NAME": "django.contrib.auth.password_validation.UserAttributeSimilarityValidator"},
    {"NAME": "django.contrib.auth.password_validation.MinimumLengthValidator", "OPTIONS": {"min_length": 12}},
    {"NAME": "django.contrib.auth.password_validation.CommonPasswordValidator"},
    {"NAME": "django.contrib.auth.password_validation.NumericPasswordValidator"},
]

# Langues : français (langue des textes du code), anglais britannique et américain. La langue
# par défaut de l'installation se règle par PSA_LANGUE ; chacun peut choisir la sienne dans le menu.
# Ajouter une langue : docs/langues.md.
LANGUAGES = [(x.code, x.nom) for x in LANGUES]
PSA_LANGUE = (os.environ.get("PSA_LANGUE") or "fr").strip().lower()
LANGUAGE_CODE = PSA_LANGUE if PSA_LANGUE in dict(LANGUAGES) else "fr"
# Devise principale (prix de vente, devis, factures, tableaux de bord) : EUR, USD, GBP, CHF ou CAD.
# L'assistant d'installation (étape Société) la remplace ; voir langues/devises.py.
PSA_DEVISE = (os.environ.get("PSA_DEVISE") or "EUR").strip().upper()
LOCALE_PATHS = [BASE_DIR / "locale"]
FORMAT_MODULE_PATH = ["langues.formats"]
LANGUAGE_COOKIE_NAME = "psa_langue"
TIME_ZONE = "Europe/Paris"
USE_I18N = True
USE_TZ = True

STATIC_URL = "static/"
STATIC_ROOT = BASE_DIR / "staticfiles"
STATICFILES_DIRS = [BASE_DIR / "static"]
if PSA_THEMES_DOSSIER:
    STATICFILES_DIRS.append(("themes", PSA_THEMES_DOSSIER))
STORAGES = {
    "default": {"BACKEND": "django.core.files.storage.FileSystemStorage"},
    "staticfiles": {
        "BACKEND": "whitenoise.storage.CompressedManifestStaticFilesStorage"
        if not DEBUG
        else "django.contrib.staticfiles.storage.StaticFilesStorage"
    },
}

# Fichiers déposés : en local seulement sans serveur de fichiers (SERVEUR_FICHIERS=local, essais).
MEDIA_ROOT = Path(os.environ.get("DJANGO_MEDIA_ROOT", BASE_DIR / "media"))
FILE_UPLOAD_MAX_MEMORY_SIZE = 5 * 1024 * 1024
DATA_UPLOAD_MAX_MEMORY_SIZE = 30 * 1024 * 1024

DEFAULT_AUTO_FIELD = "django.db.models.BigAutoField"

# --- Connexion par Authentik (OpenID Connect) --------------------------------
# Le fournisseur et l'application se créent dans Authentik (voir DEPLOIEMENT.md).
OIDC_ACTIVE = bool(os.environ.get("OIDC_RP_CLIENT_ID"))
OIDC_RP_CLIENT_ID = os.environ.get("OIDC_RP_CLIENT_ID", "")
OIDC_RP_CLIENT_SECRET = os.environ.get("OIDC_RP_CLIENT_SECRET", "")
OIDC_RP_SIGN_ALGO = "RS256"
# Adresse de l'application OIDC chez Authentik, ex. https://idp.example.com/application/o/psa/
_AK = os.environ.get("OIDC_AUTHENTIK_URL", "").rstrip("/") + "/"
_AK_RACINE = _AK.split("/application/o/")[0].rstrip("/")
# Autre fournisseur OpenID Connect (Keycloak, Entra ID…) : déclarer ses adresses une à une
# (OIDC_OP_AUTHORIZATION_ENDPOINT, OIDC_OP_TOKEN_ENDPOINT, OIDC_OP_USER_ENDPOINT,
# OIDC_OP_JWKS_ENDPOINT, OIDC_OP_LOGOUT_ENDPOINT), lues dans son .well-known/openid-configuration.
OIDC_OP_AUTHORIZATION_ENDPOINT = os.environ.get("OIDC_OP_AUTHORIZATION_ENDPOINT") or f"{_AK_RACINE}/application/o/authorize/"
OIDC_OP_TOKEN_ENDPOINT = os.environ.get("OIDC_OP_TOKEN_ENDPOINT") or f"{_AK_RACINE}/application/o/token/"
OIDC_OP_USER_ENDPOINT = os.environ.get("OIDC_OP_USER_ENDPOINT") or f"{_AK_RACINE}/application/o/userinfo/"
OIDC_OP_JWKS_ENDPOINT = os.environ.get("OIDC_OP_JWKS_ENDPOINT") or f"{_AK}jwks/"
OIDC_OP_LOGOUT_ENDPOINT = os.environ.get("OIDC_OP_LOGOUT_ENDPOINT") or f"{_AK}end-session/"
OIDC_RP_SCOPES = os.environ.get("OIDC_RP_SCOPES") or "openid email profile"
# Revendication (claim) qui porte les noms des groupes de l'utilisateur.
OIDC_CLAIM_GROUPES = os.environ.get("OIDC_CLAIM_GROUPES") or "groups"
OIDC_STORE_ID_TOKEN = True
OIDC_OP_LOGOUT_URL_METHOD = "comptes.oidc.url_deconnexion"
# Groupes Authentik : accès à Zapram PSA et droits d'administration.
# (Anciennes variables CRM_GROUPE_* encore lues si les nouvelles ne sont pas déclarées.)
PSA_GROUPE_UTILISATEURS = os.environ.get("PSA_GROUPE_UTILISATEURS") or "PSA - utilisateurs"
PSA_GROUPE_ADMINS = os.environ.get("PSA_GROUPE_ADMINS") or "PSA - administrateurs"
# Anciens noms (« CRM - … ») acceptés le temps du renommage des groupes dans Authentik :
# la connexion marche avant comme après. Vider PSA_GROUPES_ANCIENS une fois le renommage fait.
_ANCIENS = env_liste("PSA_GROUPES_ANCIENS", "")
PSA_GROUPES_UTILISATEURS = {PSA_GROUPE_UTILISATEURS} | {g for g in _ANCIENS if g.endswith(" - utilisateurs")}
PSA_GROUPES_ADMINS = {PSA_GROUPE_ADMINS} | {g for g in _ANCIENS if g.endswith(" - administrateurs")}
# Groupes Authentik jamais proposés dans « Droits d'accès » (en plus des groupes du PSA, du portail et d'authentik Admins).
DROITS_GROUPES_IGNORES = env_liste("DROITS_GROUPES_IGNORES", "")

# Portail client (SUPPORT_HOTE_PORTAIL) : fournisseur Authentik distinct (slug support).
SUPPORT_OIDC_ACTIVE = bool(os.environ.get("SUPPORT_OIDC_RP_CLIENT_ID"))
SUPPORT_OIDC_RP_CLIENT_ID = os.environ.get("SUPPORT_OIDC_RP_CLIENT_ID", "")
SUPPORT_OIDC_RP_CLIENT_SECRET = os.environ.get("SUPPORT_OIDC_RP_CLIENT_SECRET", "")
_AK_SUPPORT = os.environ.get("SUPPORT_OIDC_AUTHENTIK_URL", f"{_AK_RACINE}/application/o/support/").rstrip("/") + "/"
SUPPORT_OIDC_OP_AUTHORIZATION_ENDPOINT = OIDC_OP_AUTHORIZATION_ENDPOINT
SUPPORT_OIDC_OP_TOKEN_ENDPOINT = OIDC_OP_TOKEN_ENDPOINT
SUPPORT_OIDC_OP_USER_ENDPOINT = OIDC_OP_USER_ENDPOINT
SUPPORT_OIDC_OP_JWKS_ENDPOINT = f"{_AK_SUPPORT}jwks/"
SUPPORT_OIDC_OP_LOGOUT_ENDPOINT = f"{_AK_SUPPORT}end-session/"

AUTHENTICATION_BACKENDS = ["django.contrib.auth.backends.ModelBackend"]
if OIDC_ACTIVE:
    AUTHENTICATION_BACKENDS.insert(0, "comptes.oidc.AuthentikBackend")
if SUPPORT_OIDC_ACTIVE:
    AUTHENTICATION_BACKENDS.insert(0, "support.oidc.PortailBackend")

LOGIN_URL = "/connexion/"
LOGIN_REDIRECT_URL = "/"
LOGIN_REDIRECT_URL_FAILURE = "/connexion/?refus=1"  # compte Authentik hors des groupes CRM
# Inchangé : c'est l'adresse de retour déclarée côté Authentik ; elle renvoie vers /connexion/.
LOGOUT_REDIRECT_URL = "/admin/login/"

# --- Sécurité derrière Caddy (HTTPS terminé par Caddy, Traefik de Coolify) ----
SECURE_PROXY_SSL_HEADER = ("HTTP_X_FORWARDED_PROTO", "https")
USE_X_FORWARDED_HOST = True
if not DEBUG:
    SESSION_COOKIE_SECURE = True
    CSRF_COOKIE_SECURE = True
    SESSION_COOKIE_AGE = 60 * 60 * 12
    SECURE_CONTENT_TYPE_NOSNIFF = True
    # HSTS et redirection HTTPS : d'ordinaire posés par le proxy HTTPS (voir conteneur/Caddyfile).
    # Sans proxy qui s'en charge, les activer ici (la sonde /sante/ reste en HTTP).
    SECURE_HSTS_SECONDS = int(os.environ.get("DJANGO_HSTS_SECONDES", "0") or 0)
    SECURE_HSTS_INCLUDE_SUBDOMAINS = False
    SECURE_SSL_REDIRECT = env_bool("DJANGO_REDIRECTION_HTTPS", False)
    SECURE_REDIRECT_EXEMPT = [r"^sante/$"]

# --- E-mails sortants (SMTP) ----------------------------------------------------
EMAIL_BACKEND = os.environ.get("EMAIL_BACKEND", "django.core.mail.backends.smtp.EmailBackend")
EMAIL_HOST = os.environ.get("EMAIL_HOST", "localhost")
EMAIL_PORT = int(os.environ.get("EMAIL_PORT", "465"))
EMAIL_USE_SSL = env_bool("EMAIL_USE_SSL", True)
# STARTTLS (port 587) : EMAIL_USE_TLS=1 avec EMAIL_USE_SSL=0.
EMAIL_USE_TLS = env_bool("EMAIL_USE_TLS", False) and not EMAIL_USE_SSL
EMAIL_HOST_USER = os.environ.get("EMAIL_HOST_USER", "")
EMAIL_HOST_PASSWORD = os.environ.get("EMAIL_HOST_PASSWORD", "")
DEFAULT_FROM_EMAIL = os.environ.get(
    "DEFAULT_FROM_EMAIL", f"Zapram PSA <{EMAIL_HOST_USER}>" if "@" in EMAIL_HOST_USER else "webmaster@localhost")
# Serveur IMAP par défaut des boîtes relevées (support, copie des envois) : celui du SMTP.
_IMAP_HOTE = os.environ.get("IMAP_HOTE", EMAIL_HOST)

# --- Envoi des devis et factures au client : boîte commerciale -----------------
# Adresse d'expédition (et de réponse) des devis et factures. Le compte SMTP est celui du PSA
# (EMAIL_HOST_USER) ; pour un autre compte, ENVOIS_SMTP_UTILISATEUR et ENVOIS_SMTP_MOT_DE_PASSE
# (secret : variable d'environnement secrète, jamais dans le dépôt).
ENVOIS_EMAIL = os.environ.get("ENVOIS_EMAIL", EMAIL_HOST_USER)
ENVOIS_NOM = os.environ.get("ENVOIS_NOM", "")  # vide : « Prénom Nom · <société> » de la personne connectée
ENVOIS_SMTP_UTILISATEUR = os.environ.get("ENVOIS_SMTP_UTILISATEUR", ENVOIS_EMAIL)
ENVOIS_SMTP_MOT_DE_PASSE = os.environ.get("ENVOIS_SMTP_MOT_DE_PASSE", "")
# Copie rangée par IMAP dans ce dossier de la boîte (vide : pas de copie).
ENVOIS_IMAP_HOTE = os.environ.get("ENVOIS_IMAP_HOTE", _IMAP_HOTE)
ENVOIS_IMAP_ENVOYES = os.environ.get("ENVOIS_IMAP_ENVOYES", "Sent")

# --- Réglages métier ----------------------------------------------------------
# Déplacements : point de départ affiché à l'écran (ex. « nos locaux de Lyon ») et majoration
# en montagne, en pourcentage. La grille des tranches se saisit à l'écran.
DEPLACEMENT_DEPART = os.environ.get("DEPLACEMENT_DEPART", "").strip() or "vos locaux"
DEPLACEMENT_MAJORATION_MONTAGNE = int(os.environ.get("DEPLACEMENT_MAJORATION_MONTAGNE", "30"))
# Anciens préfixes de tickets encore reconnus dans les objets de mails et les liens (ex. « ZAP,INC »).
SUPPORT_PREFIXES_ANCIENS = [p.upper() for p in env_liste("SUPPORT_PREFIXES_ANCIENS", "")]
# Facturation des tickets (cumul mensuel) : articles du catalogue qui donnent le tarif horaire HT
# (le taux horaire d'un contrat de régie passe avant), et délai de paiement hors devis (jours).
FACTURATION_ARTICLE_HEURE_DISTANCE = os.environ.get("FACTURATION_ARTICLE_HEURE_DISTANCE", "SUPPORT-DISTANCE")
FACTURATION_ARTICLE_HEURE_SUR_PLACE = os.environ.get("FACTURATION_ARTICLE_HEURE_SUR_PLACE", "SUPPORT-SUR-PLACE")
FACTURATION_DELAI_PAIEMENT = int(os.environ.get("FACTURATION_DELAI_PAIEMENT", "30"))
# Proposition envoyée : relance créée automatiquement après ce délai (jours).
RELANCE_PROPOSITION_JOURS = int(os.environ.get("RELANCE_PROPOSITION_JOURS", "10"))
# PDF des devis : émetteur, taux de TVA (0 = « TVA non applicable, art. 293 B du CGI ») et mentions de bas de page.
# Lignes séparées par « | » dans les variables d'environnement.
DEVIS_TVA_TAUX = os.environ.get("DEVIS_TVA_TAUX", "20")
DEVIS_EMETTEUR = {
    "nom": os.environ.get("DEVIS_EMETTEUR_NOM", "") or PSA_SOCIETE_NOM,
    "lignes": [l.strip() for l in os.environ.get("DEVIS_EMETTEUR_LIGNES", "").split("|") if l.strip()],
}
DEVIS_MENTIONS = [l.strip() for l in os.environ.get(
    "DEVIS_MENTIONS", "Devis gratuit. Prix en euros. Toute prestation non prévue au devis fera l'objet d'un "
    "devis complémentaire.").split("|") if l.strip()]
# --- Serveur de fichiers (dossiers des clients) : choisi à l'installation -----------------------
# nextcloud, kdrive, dropbox, smb, google_drive, onedrive ou local (voir le paquet « fichiers »). Vide : Nextcloud si NEXTCLOUD_URL est
# renseigné, sinon le dossier local.
SERVEUR_FICHIERS = os.environ.get("SERVEUR_FICHIERS", "").strip().lower()
# Dossier des clients sur le serveur de fichiers, tel qu'affiché aux utilisateurs (nom historique,
# valable pour tous les fournisseurs).
NEXTCLOUD_RACINE_CLIENTS = os.environ.get("NEXTCLOUD_RACINE_CLIENTS", "CLIENTS")
# kDrive d'Infomaniak (WebDAV) : ID du kDrive, e-mail du compte, mot de passe d'application,
# dossier du kDrive qui contient la racine des clients (vide : racine du kDrive).
KDRIVE_ID = os.environ.get("KDRIVE_ID", "").strip()
KDRIVE_UTILISATEUR = os.environ.get("KDRIVE_UTILISATEUR", "").strip()
KDRIVE_MOT_DE_PASSE = os.environ.get("KDRIVE_MOT_DE_PASSE", "")
KDRIVE_DOSSIER = os.environ.get("KDRIVE_DOSSIER", "").strip()
KDRIVE_URL = os.environ.get("KDRIVE_URL", "").strip()  # facultatif : remplace https://<ID>.connect.kdrive.infomaniak.com
# Dropbox (API v2) : clé et secret de l'application, jeton de renouvellement (hors ligne).
DROPBOX_CLE_APP = os.environ.get("DROPBOX_CLE_APP", "").strip()
DROPBOX_SECRET_APP = os.environ.get("DROPBOX_SECRET_APP", "").strip()
DROPBOX_JETON_RENOUVELLEMENT = os.environ.get("DROPBOX_JETON_RENOUVELLEMENT", "").strip()
DROPBOX_DOSSIER = os.environ.get("DROPBOX_DOSSIER", "").strip()
# NAS Synology ou autre partage SMB 2/3 (port 445 joignable depuis le PSA).
SMB_SERVEUR = os.environ.get("SMB_SERVEUR", "").strip()
SMB_PARTAGE = os.environ.get("SMB_PARTAGE", "").strip()
SMB_UTILISATEUR = os.environ.get("SMB_UTILISATEUR", "").strip()
SMB_MOT_DE_PASSE = os.environ.get("SMB_MOT_DE_PASSE", "")
SMB_DOSSIER = os.environ.get("SMB_DOSSIER", "").strip()
SMB_PORT = int(os.environ.get("SMB_PORT", "445"))
SMB_CHIFFREMENT = env_bool("SMB_CHIFFREMENT", True)
# Google Drive : drive partagé et clé JSON d'un compte de service qui en est membre.
GOOGLE_DRIVE_ID = os.environ.get("GOOGLE_DRIVE_ID", "").strip()
GOOGLE_DRIVE_CLE_JSON = os.environ.get("GOOGLE_DRIVE_CLE_JSON", "").strip()
GOOGLE_DRIVE_DOSSIER = os.environ.get("GOOGLE_DRIVE_DOSSIER", "").strip()
# OneDrive / SharePoint (Microsoft Graph, application Entra ID) : lecteur d'un compte ou ID de lecteur.
ONEDRIVE_LOCATAIRE = os.environ.get("ONEDRIVE_LOCATAIRE", "").strip()
ONEDRIVE_CLIENT_ID = os.environ.get("ONEDRIVE_CLIENT_ID", "").strip()
ONEDRIVE_SECRET_CLIENT = os.environ.get("ONEDRIVE_SECRET_CLIENT", "").strip()
ONEDRIVE_UTILISATEUR = os.environ.get("ONEDRIVE_UTILISATEUR", "").strip()
ONEDRIVE_LECTEUR = os.environ.get("ONEDRIVE_LECTEUR", "").strip()
ONEDRIVE_DOSSIER = os.environ.get("ONEDRIVE_DOSSIER", "").strip()
# Accès WebDAV à Nextcloud (compte de service, mot de passe d'application). Sert aussi à l'agenda
# et à Nextcloud Talk, quel que soit le serveur de fichiers.
NEXTCLOUD_URL = os.environ.get("NEXTCLOUD_URL", "")
NEXTCLOUD_UTILISATEUR = os.environ.get("NEXTCLOUD_UTILISATEUR", "")
NEXTCLOUD_MOT_DE_PASSE = os.environ.get("NEXTCLOUD_MOT_DE_PASSE", "")
# Nom sous lequel le compte de service voit la racine des clients : un dossier partagé
# apparaît à la racine du compte qui le reçoit (« CLIENTS » et non « ZAPRAM/CLIENTS »).
NEXTCLOUD_RACINE_COMPTE = os.environ.get("NEXTCLOUD_RACINE_COMPTE", NEXTCLOUD_RACINE_CLIENTS)

# Signature électronique des devis : adresse par défaut de l'instance Docuseal (ex. https://sign.example.com).
DOCUSEAL_URL = os.environ.get("DOCUSEAL_URL", "")

# --- Bons de commande : rendez-vous -------------------------------------------
# Prise de rendez-vous par le client sur cal.diy (ex. https://cal.example.com) : page de réservation
# (profil ou type de rendez-vous, ex. « prenom-nom/intervention ») pré-remplie par le PSA. Vide = désactivé.
CALDIY_URL = os.environ.get("CALDIY_URL", "")
CALDIY_TYPE_RDV = os.environ.get("CALDIY_TYPE_RDV", "")
# Rendez-vous commercial proposé sur le portail support (type de rendez-vous cal.diy,
# ex. « prenom-nom/rdv-commercial »). Vide = bouton masqué.
CALDIY_TYPE_RDV_COMMERCIAL = os.environ.get("CALDIY_TYPE_RDV_COMMERCIAL", "")
# Secret du webhook cal.diy (réservation prise, déplacée, annulée) : variable d'environnement secrète.
# Vide = webhook refusé.
CALDIY_WEBHOOK_SECRET = os.environ.get("CALDIY_WEBHOOK_SECRET", "")
# Calendrier de travail Nextcloud où le PSA écrit les interventions (URI tel que le voit le compte
# de service, ex. « personal_shared_by_<utilisateur> » pour un agenda partagé).
NEXTCLOUD_AGENDA = os.environ.get("NEXTCLOUD_AGENDA", "personal")
RDV_DUREE_MINUTES = int(os.environ.get("RDV_DUREE_MINUTES", "120"))

# --- Support -----------------------------------------------------------------
# Portail client : servi par la même application, sous un autre nom d'hôte.
# Vide = pas de portail séparé.
SUPPORT_HOTE_PORTAIL = os.environ.get("SUPPORT_HOTE_PORTAIL", "")
# Adresse de l'équipe : par défaut le premier nom de DJANGO_ALLOWED_HOSTS.
SUPPORT_CRM_URL = os.environ.get(
    "SUPPORT_CRM_URL", f"https://{_HOTES_PUBLICS[0]}" if _HOTES_PUBLICS else "http://localhost:8000")
SUPPORT_PORTAIL_URL = os.environ.get(
    "SUPPORT_PORTAIL_URL", f"https://{SUPPORT_HOTE_PORTAIL}" if SUPPORT_HOTE_PORTAIL else SUPPORT_CRM_URL)
# Groupe Authentik des clients autorisés sur le portail (comptes externes).
SUPPORT_GROUPE_CLIENTS = os.environ.get("SUPPORT_GROUPE_CLIENTS", "Support - clients")
# Groupe Authentik de chaque client, rangé par code client : « Client - CU2701-0003 ».
SUPPORT_GROUPE_CLIENT_PREFIXE = os.environ.get("SUPPORT_GROUPE_CLIENT_PREFIXE", "Client - ")
# Invitation au portail : le CRM crée le compte client par l'API d'Authentik (compte de service).
SUPPORT_AUTHENTIK_API = os.environ.get("SUPPORT_AUTHENTIK_API", f"{_AK_RACINE}/api/v3")
SUPPORT_AUTHENTIK_JETON = os.environ.get("SUPPORT_AUTHENTIK_JETON", "")
SUPPORT_INVITATION_DUREE = os.environ.get("SUPPORT_INVITATION_DUREE", "days=7")
# Adresse du support (expéditeur et réponse) ; relevée en IMAP si le mot de passe est fourni.
SUPPORT_EMAIL = os.environ.get("SUPPORT_EMAIL", EMAIL_HOST_USER)
SUPPORT_FROM_EMAIL = os.environ.get(
    "SUPPORT_FROM_EMAIL", f"Support {PSA_SOCIETE_NOM} <{SUPPORT_EMAIL}>" if SUPPORT_EMAIL else DEFAULT_FROM_EMAIL)
# Adresses prévenues d'un nouveau ticket quand personne n'est assigné (par défaut : la boîte du support).
SUPPORT_NOTIFIER = env_liste("SUPPORT_NOTIFIER", SUPPORT_EMAIL)
SUPPORT_IMAP_HOTE = os.environ.get("SUPPORT_IMAP_HOTE", _IMAP_HOTE)
SUPPORT_IMAP_UTILISATEUR = os.environ.get("SUPPORT_IMAP_UTILISATEUR", SUPPORT_EMAIL)
SUPPORT_IMAP_MOT_DE_PASSE = os.environ.get("SUPPORT_IMAP_MOT_DE_PASSE", "")
SUPPORT_IMAP_DOSSIER = os.environ.get("SUPPORT_IMAP_DOSSIER", "INBOX")
# Heures ouvrées pour les SLA : lundi (0) à vendredi (4), 9 h à 18 h, hors jours fériés.
SUPPORT_JOURS_OUVRES = [int(j) for j in env_liste("SUPPORT_JOURS_OUVRES", "0,1,2,3,4")]
SUPPORT_HORAIRES = tuple(int(h) for h in os.environ.get("SUPPORT_HORAIRES", "9-18").split("-"))
# Automatismes (commande support_automatismes, toutes les 15 minutes).
SUPPORT_RELANCE_JOURS = int(os.environ.get("SUPPORT_RELANCE_JOURS", "3"))
SUPPORT_RESOLUTION_SANS_REPONSE_JOURS = int(os.environ.get("SUPPORT_RESOLUTION_SANS_REPONSE_JOURS", "7"))
SUPPORT_FERMETURE_JOURS = int(os.environ.get("SUPPORT_FERMETURE_JOURS", "5"))
SUPPORT_ALERTE_SLA_HEURES = int(os.environ.get("SUPPORT_ALERTE_SLA_HEURES", "2"))
# Chrono : à l'ouverture d'un ticket de service (ces types), le PSA propose de lancer le chrono.
CHRONO_TYPES_INVITATION = env_liste("CHRONO_TYPES_INVITATION", "incident,demande")
# Problèmes : repérage des incidents qui se répètent (nombre d'incidents semblables, sur combien de jours)
PROBLEMES_SEUIL = int(os.environ.get("PROBLEMES_SEUIL", "3"))
PROBLEMES_JOURS = int(os.environ.get("PROBLEMES_JOURS", "7"))

LOGGING = {
    "version": 1,
    "disable_existing_loggers": False,
    "handlers": {"console": {"class": "logging.StreamHandler"}},
    "root": {"handlers": ["console"], "level": os.environ.get("DJANGO_LOG_LEVEL", "INFO")},
    # Mise en page des PDF (WeasyPrint, fontTools) : très bavardes au niveau INFO.
    "loggers": {n: {"level": "WARNING"} for n in ("weasyprint", "fontTools")},
}

# --- Documentation clients : secrets lus dans 1Password par un serveur Connect -------
# Serveur 1Password Connect (réseau interne) ; jeton en lecture seule, limité aux coffres
# des clients « <code> - <nom> ». Le jeton est un secret : variable d'environnement secrète.
ONEPASSWORD_CONNECT_URL = os.environ.get("ONEPASSWORD_CONNECT_URL", "")
ONEPASSWORD_CONNECT_JETON = os.environ.get("ONEPASSWORD_CONNECT_JETON", "")
