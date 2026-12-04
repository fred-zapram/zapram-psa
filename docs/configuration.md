# Référence des réglages

Tout se règle par variables d'environnement. Le modèle commenté est
[`.env.exemple`](../.env.exemple) ; cette page décrit chaque variable. Une variable absente prend
la valeur par défaut indiquée.

Au démarrage, le PSA vérifie les réglages indispensables : en production (`DJANGO_DEBUG=0`), une
erreur `psa.E***` arrête le démarrage avec un message qui dit quoi corriger, et l'ancienne version
reste en service. Contrôle à tout moment : `python manage.py check --deploy`.

## Secrets

Une variable marquée **secret** ne s'écrit jamais dans `.env` ni dans un dépôt. En production,
les secrets sont **chiffrés sur le disque** et déchiffrés en mémoire au démarrage : voir
[secrets.md](secrets.md) et l'outil `psa-secrets`. Le PSA les reçoit par l'un de ces canaux :

1. **Identifiants systemd** (`ImportCredential=psa.*`, installation sans conteneur) : chaque
   secret chiffré `psa.NOM` est déchiffré par systemd dans `$CREDENTIALS_DIRECTORY`, lu par le PSA.
2. **Dossier de secrets** : `PSA_SECRETS_DOSSIER=/run/secrets/psa`. Chaque fichier `NOM.txt` (ou
   `NOM`) devient la variable `NOM`. Avec Docker Compose, ce dossier est un montage en mémoire
   alimenté par le service systemd (`PSA_SECRETS_HOTE=/run/zapram-psa/secrets` dans `.env`).
3. **Un fichier par variable** : `NOM_FILE=/chemin/du/fichier` (convention Docker et Kubernetes).
4. **Gestionnaire de secrets de l'hébergeur** (Coolify « Is Secret », Kubernetes `Secret`), qui
   injecte la variable directement.

Seuls les noms des familles du PSA sont lus (`DJANGO_`, `DATABASE_`, `POSTGRES_`, `OIDC_`,
`SUPPORT_`, `EMAIL_`, `ENVOIS_`, `NEXTCLOUD_`, `INTEGRATION_`, `ONEPASSWORD_`, `CALDIY_`, `PSA_`),
espaces et fin de ligne retirés. Une variable déjà présente dans l'environnement l'emporte. Un
fichier illisible arrête le démarrage avec son chemin, jamais son contenu.

## Société et apparence

Ces réglages se font aussi à l'écran, dans l'assistant d'installation (*Réglages › Installation*,
ouvert aux administrateurs au premier lancement) : nom, sigle, couleurs et logos importés y
remplacent les valeurs ci-dessous. Voir [l'assistant d'installation](installation/assistant.md).

| Variable | Défaut | Rôle |
| --- | --- | --- |
| `PSA_SOCIETE_NOM` | vide | Société qui exploite l'installation : e-mails, devis, portail, PDF. **À régler.** |
| `PSA_THEME` | `neutre` | Thème graphique. Un thème maison se range dans `PSA_THEMES_DOSSIER/<nom>/` (`theme.json`, logo, feuille de style, identité LaTeX). |
| `PSA_LANGUE` | `fr` | Langue par défaut de l'interface et des documents envoyés aux clients : `fr`, `en-gb` ou `en-us`. Chacun peut choisir la sienne en bas du menu (voir [langues.md](langues.md)). |
| `PSA_DEVISE` | `EUR` | Devise principale : prix de vente, devis, factures, tableaux de bord. `EUR`, `USD`, `GBP`, `CHF` ou `CAD`. Le choix fait dans l'assistant d'installation (étape Société) la remplace. Le format suit la langue : `12 345,60 $` en français, `$12,345.60` en anglais (voir [langues.md](langues.md#devise-principale)). |
| `PSA_THEMES_DOSSIER` | vide | Dossier des thèmes maison, hors de l'image (monté en lecture seule). |
| `PSA_ASSISTANT` | `1` | Ouvre l'assistant d'installation aux administrateurs au premier lancement. `0` pour une installation entièrement décrite par l'environnement. |
| `PSA_PORTAIL_PIED` | nom de la société | Texte du bas de page du portail client. |
| `PSA_SOURCE_URL` | dépôt du projet | Adresse du code source, proposée sur la page de connexion et au pied du portail (AGPL, article 13). Si vous modifiez le logiciel, indiquez l'adresse du code de votre version. |

### Thème par défaut (`neutre`)

Ses couleurs déclinent le Pantone 14-4812 Aqua Splash (#85CED1). Chaque couple texte et fond
respecte le niveau AA des WCAG (contraste d'au moins 4,5:1), en mode clair comme en mode sombre.

| Clé de `theme.json` | Valeur | Usage | Contraste vérifié |
| --- | --- | --- | --- |
| `principale` | `#157175` | Boutons, liens et accents du mode clair | 5,75:1 sous du texte blanc, 5,33:1 sur le fond de page |
| `nuit` | `#0C3031` | Barre latérale, en-tête du portail | 14,16:1 sous du texte blanc |
| `ciel` | `#85CED1` | Aqua Splash : repères sur la barre, boutons du mode sombre | 7,92:1 sur `nuit`, 10,67:1 sous le texte sombre des boutons |
| `pale` | `#E1F3F4` | Fonds teintés du mode clair | 5,02:1 sous `principale` |
| `accent_sombre` | `#85CED1` | Liens et accents du mode sombre | 9,85:1 sur les cartes sombres |
| `accent_fond_sombre` | `#123436` | Fonds teintés du mode sombre | 7,48:1 sous `accent_sombre` |

Un thème maison qui ne donne pas toutes ses couleurs reprend celles-ci pour les clés manquantes.

## Options

Les fonctions optionnelles sont désactivées par défaut. Une option est active si son code figure
dans `PSA_OPTIONS` (imposée par l'exploitant) **ou** si elle est cochée dans l'assistant
d'installation (Réglages › Installation). Une option absente masque ses écrans, son menu et ses
tâches (adresses en 404) ; ses tables existent quand même et ses données restent en base si on la
retire.

| Variable | Défaut | Rôle |
| --- | --- | --- |
| `PSA_OPTIONS` | vide | Options imposées, séparées par des virgules (ex. `contrats_recurrents,controle_parc`). Vide : celles cochées dans l'assistant seulement. |
| `PSA_DOLIBARR_URL` | vide | Option `reprise_dolibarr` : adresse du Dolibarr à reprendre ([guide](reprise-dolibarr.md)). |
| `PSA_DOLIBARR_CLE_API` | — | **Secret.** Option `reprise_dolibarr` : clé d'API d'un utilisateur Dolibarr en lecture seule. |

Options disponibles :

- `contrats_recurrents` : périodicités, engagement, lignes et arrondis par contrat, échéances
  facturées (voir [contrats-recurrents.md](contrats-recurrents.md)).
- `controle_parc` : avec `contrats_recurrents`, ne facture que les contrats dont les quantités
  correspondent au parc remonté (Datto, Mosyle…) et alerte sur les écarts.
- `achats_stock` : fournisseurs, commandes fournisseurs reliées aux bons de commande, réceptions,
  stock par entrepôt, numéros de série, bons de livraison, achats en devises. Module « Achats et
  stock » des droits d'accès (groupe de départ : Office). Voir [fonctionnalites.md](fonctionnalites.md#achats-et-stock-option-achats_stock).
- `pennylane` : finance complète via Pennylane (trésorerie, factures fournisseurs, mandats de
  prélèvement, alerte impayés, export FEC). Le connecteur Pennylane de base n'en a pas besoin.
  Voir `integrations_pennylane/README.md`.
- `reprise_dolibarr` : commande `dolibarr_reprendre` (articles, clients, contacts, contrats, parc).

Dans le code : `from installation.options import option_active` puis `option_active("achats_stock")`
(ne pas lire `settings.PSA_OPTIONS`, qui ignore l'assistant) ; un module du catalogue des droits
déclare son option par `option="achats_stock"`.

## Application

| Variable | Défaut | Rôle |
| --- | --- | --- |
| `DJANGO_SECRET_KEY` | — | **Secret, obligatoire.** Clé de signature des sessions : `openssl rand -base64 48`. La changer déconnecte tout le monde. |
| `DJANGO_DEBUG` | `0` | `1` seulement sur un poste de développement (SQLite, messages détaillés). |
| `DJANGO_ALLOWED_HOSTS` | vide | **Obligatoire.** Noms publics séparés par des virgules ; le premier est l'adresse de l'équipe, utilisée dans les liens des e-mails. Ajouter le nom du portail. |
| `DJANGO_CSRF_TRUSTED_ORIGINS` | `https://<nom>` pour chaque nom | Origines acceptées pour les formulaires. |
| `DJANGO_HSTS_SECONDES` | `0` | En-tête HSTS envoyé par le PSA (`31536000` = un an) si le proxy ne l'envoie pas. |
| `DJANGO_REDIRECTION_HTTPS` | `0` | `1` : le PSA redirige lui-même HTTP vers HTTPS (sauf `/sante/`). |
| `DJANGO_LOG_LEVEL` | `INFO` | Niveau des journaux (`WARNING` pour alléger, `DEBUG` pour diagnostiquer). |
| `DJANGO_MEDIA_ROOT` | `<code>/media` | Dossier des fichiers déposés. À placer sur un volume persistant et à sauvegarder. |
| `SUPPORT_CRM_URL` | `https://<premier nom>` | Adresse de l'équipe dans les liens, si elle diffère du premier nom. |
| `GUNICORN_WORKERS` | `2` | Processus web (image Docker). Environ 120 Mo chacun. |
| `PSA_SECRETS_HOTE` | `./secrets` | Docker Compose : dossier de la machine monté dans les conteneurs. `/run/zapram-psa/secrets` avec les secrets chiffrés. |
| `COMPOSE_PROFILES` | vide | Docker Compose : `https` lance Caddy (certificats, redirection HTTPS). |
| `PSA_TACHES_DESACTIVEES` | vide | Tâches que `psa_planificateur` ne lance pas, séparées par des virgules (`support_relever_mails`, `integrations_synchroniser`, `support_automatismes`, `droits_synchroniser`). |

## Base de données (PostgreSQL 14 ou plus)

Sans aucune de ces variables, le PSA utilise SQLite : réservé au développement.

| Variable | Défaut | Rôle |
| --- | --- | --- |
| `POSTGRES_HOST` | — | Hôte PostgreSQL, ou dossier du socket local (`/var/run/postgresql` : authentification par le compte système, sans mot de passe). |
| `POSTGRES_PORT` | `5432` | |
| `POSTGRES_DB` | `psa` | |
| `POSTGRES_USER` | `psa` | |
| `POSTGRES_PASSWORD` | — | **Secret.** Inutile avec le socket local. |
| `DATABASE_URL` | — | **Secret** (contient le mot de passe). Alternative : `postgres://utilisateur:motdepasse@hote:5432/base`. |

## Connexion de l'équipe (OpenID Connect)

Voir [identite.md](identite.md) pour le pas à pas par fournisseur.

| Variable | Défaut | Rôle |
| --- | --- | --- |
| `OIDC_AUTHENTIK_URL` | — | Authentik : adresse de l'application (`https://idp…/application/o/<slug>/`) ; les adresses de connexion en sont déduites. |
| `OIDC_OP_AUTHORIZATION_ENDPOINT`, `OIDC_OP_TOKEN_ENDPOINT`, `OIDC_OP_USER_ENDPOINT`, `OIDC_OP_JWKS_ENDPOINT`, `OIDC_OP_LOGOUT_ENDPOINT` | déduites d'Authentik | Autre fournisseur : les cinq adresses de son `.well-known/openid-configuration`. |
| `OIDC_RP_CLIENT_ID` | — | **Obligatoire.** Identifiant du client OIDC. |
| `OIDC_RP_CLIENT_SECRET` | — | **Secret, obligatoire.** |
| `OIDC_RP_SCOPES` | `openid email profile` | Ajouter le scope qui expose les groupes si le fournisseur en demande un. |
| `OIDC_CLAIM_GROUPES` | `groups` | Revendication qui porte les groupes (`roles` avec les rôles d'application Entra). |
| `PSA_GROUPE_UTILISATEURS` | `PSA - utilisateurs` | Groupe qui ouvre l'accès au PSA. |
| `PSA_GROUPE_ADMINS` | `PSA - administrateurs` | Groupe des administrateurs (réglages, droits, intégrations). |
| `PSA_GROUPES_ANCIENS` | vide | Anciens noms de groupes encore acceptés pendant un renommage. |
| `DROITS_GROUPES_IGNORES` | vide | Groupes jamais proposés dans *Réglages › Droits d'accès*. |

## E-mails

| Variable | Défaut | Rôle |
| --- | --- | --- |
| `EMAIL_HOST` | `localhost` | Serveur SMTP. |
| `EMAIL_PORT` | `465` | |
| `EMAIL_USE_SSL` | `1` | SSL implicite (port 465). Mettre `0` et `EMAIL_USE_TLS=1` pour STARTTLS sur 587. |
| `EMAIL_HOST_USER` | — | Compte SMTP. |
| `EMAIL_HOST_PASSWORD` | — | **Secret.** |
| `DEFAULT_FROM_EMAIL` | `Zapram PSA <EMAIL_HOST_USER>` | Expéditeur des e-mails système. |
| `EMAIL_BACKEND` | SMTP | `django.core.mail.backends.console.EmailBackend` pour afficher les e-mails dans les journaux (essai). |
| `IMAP_HOTE` | `EMAIL_HOST` | Serveur IMAP commun aux boîtes relevées. |

## Commerce

| Variable | Défaut | Rôle |
| --- | --- | --- |
| `ENVOIS_EMAIL` | `EMAIL_HOST_USER` | Boîte qui envoie devis et factures aux clients. |
| `ENVOIS_NOM` | vide | Nom affiché de l'expéditeur. |
| `ENVOIS_SMTP_UTILISATEUR` | `ENVOIS_EMAIL` | Compte SMTP de cette boîte. |
| `ENVOIS_SMTP_MOT_DE_PASSE` | celui d'`EMAIL_HOST_USER` | **Secret.** |
| `ENVOIS_IMAP_HOTE` | `IMAP_HOTE` | Serveur où ranger la copie des envois. |
| `ENVOIS_IMAP_ENVOYES` | `Sent` | Dossier des messages envoyés. |
| `DEVIS_EMETTEUR_NOM` | `PSA_SOCIETE_NOM` | Nom de l'émetteur sur les devis. |
| `DEVIS_EMETTEUR_LIGNES` | vide | Adresse et coordonnées de l'émetteur, lignes séparées par `\|`. |
| `DEVIS_TVA_TAUX` | `20` | Taux de TVA proposé par défaut (%). |
| `RELANCE_PROPOSITION_JOURS` | `10` | Délai avant de proposer une relance d'un devis envoyé. |
| `DEPLACEMENT_DEPART` | vide | Point de départ affiché pour le calcul des déplacements. |
| `DEPLACEMENT_MAJORATION_MONTAGNE` | `30` | Majoration des déplacements en montagne (%). |
| `FACTURATION_DELAI_PAIEMENT` | `30` | Délai de paiement des factures (jours). |
| `FACTURATION_ARTICLE_HEURE_DISTANCE` | `SUPPORT-DISTANCE` | Code catalogue de l'heure de support à distance facturée depuis les tickets. |
| `FACTURATION_ARTICLE_HEURE_SUR_PLACE` | `SUPPORT-SUR-PLACE` | Code catalogue de l'heure sur place. |
| `DOCUSEAL_URL` | vide | Serveur Docuseal (signature électronique). Vide : désactivé. |
| `CALDIY_URL` | vide | Serveur cal.diy (prise de rendez-vous). Vide : désactivé. |
| `CALDIY_TYPE_RDV` | vide | Type de rendez-vous des interventions (`utilisateur/type`). |
| `CALDIY_TYPE_RDV_COMMERCIAL` | vide | Type de rendez-vous commercial. |
| `CALDIY_WEBHOOK_SECRET` | — | **Secret.** Signature des notifications cal.diy. |
| `RDV_DUREE_MINUTES` | `120` | Durée par défaut d'une intervention. |

## Support et portail client

| Variable | Défaut | Rôle |
| --- | --- | --- |
| `SUPPORT_EMAIL` | `EMAIL_HOST_USER` | Boîte du support : expéditeur des réponses, relevée en IMAP si un mot de passe est fourni. |
| `SUPPORT_FROM_EMAIL` | `Support <société> <SUPPORT_EMAIL>` | Expéditeur affiché. |
| `SUPPORT_IMAP_HOTE` | `IMAP_HOTE` | |
| `SUPPORT_IMAP_UTILISATEUR` | `SUPPORT_EMAIL` | |
| `SUPPORT_IMAP_MOT_DE_PASSE` | — | **Secret.** Sans lui, pas de relève des mails. |
| `SUPPORT_IMAP_DOSSIER` | `INBOX` | |
| `SUPPORT_NOTIFIER` | `SUPPORT_EMAIL` | Adresses prévenues d'un ticket sans technicien assigné. |
| `SUPPORT_PREFIXES_ANCIENS` | vide | Anciens préfixes de tickets reconnus dans les fils de mails. |
| `SUPPORT_JOURS_OUVRES` | `0,1,2,3,4` | Jours ouvrés des SLA (lundi = 0). Les jours fériés français sont exclus. |
| `SUPPORT_HORAIRES` | `9-18` | Heures ouvrées des SLA. |
| `SUPPORT_ALERTE_SLA_HEURES` | `2` | Alerte avant l'échéance d'un SLA (heures ouvrées). |
| `SUPPORT_RELANCE_JOURS` | `3` | Relance d'un client qui ne répond pas. |
| `SUPPORT_RESOLUTION_SANS_REPONSE_JOURS` | `7` | Résolution automatique sans réponse du client. |
| `SUPPORT_FERMETURE_JOURS` | `5` | Fermeture d'un ticket résolu. |
| `CHRONO_TYPES_INVITATION` | `incident,demande` | Types de tickets qui proposent de lancer le chrono. |
| `PROBLEMES_SEUIL`, `PROBLEMES_JOURS` | `3`, `7` | Nombre d'incidents semblables sur combien de jours avant de suggérer un problème. |
| `SUPPORT_HOTE_PORTAIL` | vide | Nom du portail client (même application). Vide : pas de portail séparé. |
| `SUPPORT_PORTAIL_URL` | `https://<SUPPORT_HOTE_PORTAIL>` | Adresse du portail dans les e-mails. |
| `SUPPORT_OIDC_AUTHENTIK_URL` | `<Authentik>/application/o/support/` | Application Authentik du portail. |
| `SUPPORT_OIDC_RP_CLIENT_ID` | vide | Active la connexion au portail. |
| `SUPPORT_OIDC_RP_CLIENT_SECRET` | — | **Secret.** |
| `SUPPORT_GROUPE_CLIENTS` | `Support - clients` | Groupe des comptes clients autorisés sur le portail. |
| `SUPPORT_GROUPE_CLIENT_PREFIXE` | `Client - ` | Préfixe du groupe propre à chaque client (`Client - <code>`). |
| `SUPPORT_AUTHENTIK_API` | `<Authentik>/api/v3` | API Authentik (invitations, groupes, droits). |
| `SUPPORT_AUTHENTIK_JETON` | — | **Secret.** Jeton du compte de service Authentik. |
| `SUPPORT_INVITATION_DUREE` | `days=7` | Validité du lien d'invitation au portail. |

## Serveur de fichiers

Les dossiers des clients (pièces jointes du support, annexes des devis, PDF signés, documentation
permanente) vont sur **un** serveur de fichiers, choisi à l'installation. Sa carte apparaît dans
*Réglages › Intégrations*, thématique « Serveur de fichiers », avec l'état des variables et un test
de connexion ; son interrupteur suit le choix à chaque `migrate`. `manage.py check` signale une valeur
inconnue ou une variable manquante.

| Variable | Défaut | Rôle |
| --- | --- | --- |
| `SERVEUR_FICHIERS` | vide | `nextcloud`, `kdrive`, `dropbox`, `smb`, `google_drive`, `onedrive` ou `local`. Vide : le choix de l'assistant d'installation, sinon `nextcloud` si `NEXTCLOUD_URL` est renseigné, sinon `local` (dossier `DJANGO_MEDIA_ROOT`, pour les essais). |
| `NEXTCLOUD_RACINE_CLIENTS` | `CLIENTS` | Dossier des clients, tel qu'affiché aux utilisateurs (nom historique, vaut pour tous les fournisseurs). |
| `KDRIVE_ID` | vide | kDrive : le nombre qui suit `/drive/` dans l'adresse de kDrive. |
| `KDRIVE_UTILISATEUR` | vide | kDrive : adresse e-mail du compte Infomaniak. |
| `KDRIVE_MOT_DE_PASSE` | — | **Secret.** kDrive : mot de passe d'application (obligatoire avec la double authentification). |
| `KDRIVE_DOSSIER` | vide | kDrive : dossier qui contient la racine des clients (ex. `Common documents`). Vide : racine du kDrive. |
| `KDRIVE_URL` | `https://<KDRIVE_ID>.connect.kdrive.infomaniak.com` | kDrive : adresse WebDAV, à changer seulement si Infomaniak la change. |
| `DROPBOX_CLE_APP` | vide | Dropbox : *App key* de l'application créée sur dropbox.com/developers. |
| `DROPBOX_SECRET_APP` | — | **Secret.** Dropbox : *App secret*. |
| `DROPBOX_JETON_RENOUVELLEMENT` | — | **Secret.** Dropbox : *refresh token* obtenu une fois (`token_access_type=offline`). |
| `DROPBOX_DOSSIER` | vide | Dropbox : dossier qui contient la racine des clients. |
| `SMB_SERVEUR` | vide | NAS : nom ou adresse (port 445 joignable depuis le PSA : réseau local, VPN, tunnel). |
| `SMB_PARTAGE` | vide | NAS : nom du dossier partagé. |
| `SMB_UTILISATEUR` | vide | NAS : compte dédié avec lecture/écriture sur le partage (`DOMAINE\compte` au besoin). |
| `SMB_MOT_DE_PASSE` | — | **Secret.** NAS : mot de passe du compte. |
| `SMB_DOSSIER` | vide | NAS : sous-dossier du partage qui contient la racine des clients. |
| `SMB_PORT` | `445` | NAS : port SMB. |
| `SMB_CHIFFREMENT` | `1` | NAS : exige le chiffrement SMB 3. `0` seulement sur un réseau de confiance. |
| `GOOGLE_DRIVE_ID` | vide | Google Drive : ID du drive partagé (fin de son adresse). |
| `GOOGLE_DRIVE_CLE_JSON` | — | **Secret.** Google Drive : contenu de la clé JSON du compte de service, membre du drive partagé (« Gestionnaire de contenu »). |
| `GOOGLE_DRIVE_DOSSIER` | vide | Google Drive : dossier qui contient la racine des clients. |
| `ONEDRIVE_LOCATAIRE` | vide | OneDrive : ID du locataire Entra ID. |
| `ONEDRIVE_CLIENT_ID` | vide | OneDrive : ID de l'application (permission d'application Files.ReadWrite.All). |
| `ONEDRIVE_SECRET_CLIENT` | — | **Secret.** OneDrive : secret client de l'application. |
| `ONEDRIVE_UTILISATEUR` | vide | OneDrive : compte dont le OneDrive reçoit les fichiers (ex. `psa@exemple.fr`)… |
| `ONEDRIVE_LECTEUR` | vide | …ou ID de lecteur d'une bibliothèque SharePoint (l'un des deux). |
| `ONEDRIVE_DOSSIER` | vide | OneDrive : dossier qui contient la racine des clients. |

kDrive passe par WebDAV, absent des offres kSuite Free, kSuite Standard et my kSuite. Google Drive
exige un drive partagé (Google Workspace) : un compte de service n'a pas d'espace à lui. Nextcloud reste
utilisé pour l'agenda et Talk quand `NEXTCLOUD_URL` est renseigné, quel que soit le serveur de fichiers.

## Nextcloud, documentation, intégrations

| Variable | Défaut | Rôle |
| --- | --- | --- |
| `NEXTCLOUD_URL` | vide | Serveur Nextcloud (dossiers clients si `SERVEUR_FICHIERS` est vide ou `nextcloud`, agenda, Talk). Vide : désactivé. |
| `NEXTCLOUD_UTILISATEUR` | vide | Compte de service. |
| `NEXTCLOUD_MOT_DE_PASSE` | — | **Secret.** Mot de passe d'application. |
| `NEXTCLOUD_RACINE_CLIENTS` | `CLIENTS` | Dossier des clients, tel qu'affiché aux utilisateurs. |
| `NEXTCLOUD_RACINE_COMPTE` | `NEXTCLOUD_RACINE_CLIENTS` | Le même dossier, tel que le voit le compte de service (dossier partagé). |
| `NEXTCLOUD_AGENDA` | `personal` | Agenda où le PSA écrit les interventions. |
| `ONEPASSWORD_CONNECT_URL` | vide | Serveur 1Password Connect (documentation permanente). Vide : désactivé. |
| `ONEPASSWORD_CONNECT_JETON` | — | **Secret.** Jeton en lecture seule. |
| `INTEGRATION_<CONNECTEUR>_<SECRET>` | — | **Secrets** des connecteurs ; l'écran de chaque connecteur donne le nom exact. |
