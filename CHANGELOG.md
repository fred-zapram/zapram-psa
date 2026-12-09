# Journal des versions

Le format suit [Keep a Changelog](https://keepachangelog.com/fr/1.1.0/) et les numéros de
version suivent le [versionnage sémantique](https://semver.org/lang/fr/).

## [Non publié]

### Ajouté

- Note privée du ticket : une seule par ticket, toujours visible en tête de la colonne de droite
  (elle flotte en faisant défiler ; sur téléphone, un bouton de l'en-tête y mène). Insertions
  rapides datées et signées (Action, SAD avec le demandeur, Appel, Rappel), enregistrement sans
  recharger la page (Ctrl + Entrée), historique de toutes les versions et protection contre
  l'écrasement quand deux techniciens l'écrivent en même temps. « Note privée » dans la zone de
  réponse ajoute le texte à la fin de cette note au lieu de créer une note de plus dans le fil.
  À la mise à jour, les notes internes déjà écrites sont reprises dans la note privée de leur
  ticket (elles restent aussi dans le fil). Teinte « privée » tirée de la charte (aqua par défaut).
- Choix de la langue à la première étape de l'assistant d'installation (français, anglais UK ou
  US) : langue par défaut de l'équipe et des documents aux clients. Les étapes du pipeline, SLA,
  catégories et réponses types du support, modèles de projets et articles du tarif horaire créés
  à l'installation passent dans cette langue, s'ils n'ont pas été modifiés. L'assistant lui-même
  et les cartes des serveurs de fichiers sont traduits.
- UniFi : tableau « Clés API UniFi » dans Réglages › Intégrations › UniFi. On colle une clé par
  organisation UniFi (Fabric) : elle est essayée auprès d'UniFi, puis gardée chiffrée en base (clé
  dérivée de `DJANGO_SECRET_KEY`) et n'est plus affichée que par ses 4 derniers caractères. Une clé UniFi
  ne voit que l'organisation où elle a été créée : avec une clé par organisation, le PSA lit toutes les
  consoles des clients. `INTEGRATION_UNIFI_CLE` devient facultatif et accepte aussi plusieurs clés.
- Connecteurs : `bloc_reglages` et `urls_reglages` pour ajouter un bloc et des écrans d'administration à
  la fiche d'un connecteur.

### Modifié

- Thème neutre : l'Aqua Splash (couleur « ciel ») se voit aussi en mode clair, avec des titres de menu,
  un liseré et un fond sur l'entrée active et le symbole du logo en Aqua. Captures FR et EN refaites.
- Réponses types de départ du support signées « L'équipe support » au lieu d'un prénom (nouvelles
  installations ; les réponses déjà créées ne changent pas).

### Corrigé

- Achats et stock : la devise principale de l'installation remplace l'euro écrit en dur (devise
  par défaut des fournisseurs et des commandes, taux de change, valeur du stock, totaux convertis).
  Devise CAD ajoutée aux achats.
- Bandeau du chrono : « ce ticket », « ce problème », « cette tâche » suivent la langue de la page.

## [1.1.0] - 2026-12-04

**Mise à jour depuis 1.0.0** : les migrations s'appliquent au démarrage. Sur une installation déjà
configurée par l'environnement, poser `PSA_ASSISTANT=0` pour que l'assistant d'installation ne
s'ouvre pas. Les autres nouvelles variables ont un défaut qui garde le comportement actuel
(`PSA_LANGUE=fr`, `PSA_DEVISE=EUR`, `SERVEUR_FICHIERS` vide = Nextcloud si `NEXTCLOUD_URL` est
renseigné, `PSA_OPTIONS` vide).

### Ajouté
- Assistant d'installation (*Réglages › Installation*), ouvert aux administrateurs au premier
  lancement : nom et sigle de la société, charte graphique (couleurs, import des logos), fournisseur
  d'identité, proxy, prise de rendez-vous et agenda, serveur de fichiers (Nextcloud, kDrive, Dropbox,
  NAS Synology en SMB, Google Drive, OneDrive) et options. Chaque étape peut être passée et reprise
  plus tard. Les choix sont rangés en base ; les secrets restent dans l'environnement. Une option est
  active si elle est cochée dans l'assistant ou déclarée dans `PSA_OPTIONS`
  (`installation.options.option_active`). `PSA_ASSISTANT=0` coupe l'ouverture au lancement.
- Interface multilingue : français, anglais britannique (`en-gb`) et anglais américain (`en-us`),
  avec les formats de date, d'heure et de nombre de chacun. Langue par défaut de l'installation
  par `PSA_LANGUE`, choix personnel en bas du menu et sur la page de connexion
  ([docs/langues.md](docs/langues.md)). Premiers écrans traduits : menu et connexion.
- Devise principale de l'installation (EUR, USD, GBP, CHF, CAD), choisie dans l'assistant
  d'installation (étape Société) ou par `PSA_DEVISE`, et modifiable ensuite dans
  *Réglages › Installation*. Les montants s'écrivent selon la langue : `12 345,60 $` en français,
  `$12,345.60` en anglais. Les prix des distributeurs (TD SYNNEX) s'affichent dans leur propre devise.
- Écrans Commerce et Relation client en anglais : clients, contacts, contrats, pipeline, pistes,
  devis, relances, catalogue, bons de commande, facturation, envois et proposition commerciale.
  Les documents et mails aux clients suivent la langue de l'installation.
- Support, portail client, parc et contrats MSP, prise en main à distance, visio, chrono,
  documentation et projets en anglais, mails aux clients compris. Les noms des champs des
  formulaires se traduisent aussi, sans migration.
- Réglages en anglais : droits d'accès, importation CSV et les 18 intégrations (fiches,
  écrans, messages de test et de synchronisation, panneaux des fiches clients). Les textes des
  scripts suivent aussi la langue choisie.
- Serveur de fichiers choisi à l'installation (`SERVEUR_FICHIERS` ou l'assistant d'installation) :
  Nextcloud, kDrive d'Infomaniak (WebDAV), Dropbox, NAS Synology ou autre partage SMB
  (`smbprotocol`), Google Drive (drive partagé) ou OneDrive / SharePoint (Microsoft Graph), avec une carte par fournisseur dans *Réglages › Intégrations*
  (thématique « Serveur de fichiers ») et une vérification au démarrage. Les installations qui
  renseignent `NEXTCLOUD_URL` sans `SERVEUR_FICHIERS` restent sur Nextcloud.
- Option `contrats_recurrents` : conditions de facturation par contrat (périodicité mensuelle,
  trimestrielle, semestrielle ou annuelle, à échoir ou échu, prorata de la dernière période),
  durée d'engagement, reconduction tacite et préavis, lignes multiples à prix mensuel et dates
  communes, reprise des lignes mensuelles d'un bon de commande, règles d'arrondi du temps par
  contrat (pas de 5 min, minimum à distance, première heure indivisible sur place). Les échéances
  sont préparées et émises par la tâche planifiée Pennylane, comme les mensualités des devis.
- Option `controle_parc` : une ligne de contrat peut être liée à un compteur du périmètre
  (appareils, ordinateurs, utilisateurs, services…). Seuls les contrats sans écart avec le parc
  remonté sont facturés automatiquement ; les autres sont signalés (alignement ou facturation
  forcée à la main). Détail du périmètre en option dans le texte libre de la facture.
- Option `achats_stock` : fournisseurs et prix d'achat par fournisseur, commandes fournisseurs
  reliées à plusieurs bons de commande, achats en devises avec taux de change, réceptions partielles,
  stock multi-entrepôts valorisé au coût moyen pondéré, numéros de série, inventaires et transferts,
  bons de livraison.
- Option `pennylane` : finance complète via Pennylane, en lecture seule (Pennylane fait foi) :
  trésorerie (soldes des comptes, opérations des 4 derniers mois, opérations à justifier),
  factures fournisseurs (reste à payer, échéance, statut de paiement), mandats de prélèvement
  SEPA et GoCardless sur la fiche client avec demande de mandat envoyée par Pennylane, alerte
  impayés sur les tickets et les propositions, export FEC pour le cabinet (administrateurs),
  TVA intracommunautaire et contacts de facturation envoyés avec le client.
- Option `reprise_dolibarr` : commande `dolibarr_reprendre` qui reprend d'un Dolibarr les produits,
  clients (codes CUAAMM-XXXX gardés), contacts, contrats et le parc (CSV), avec essai à blanc,
  rapport CSV, export JSON et relance sans doublon.

### Modifié
- Thème par défaut (`neutre`) : nouvelle palette déclinée du Pantone 14-4812 Aqua Splash
  (#85CED1), contrastes WCAG AA en mode clair et sombre (docs/configuration.md).
- README bilingue français et anglais (US), avec des captures dans les deux langues.
- Une seule lecture des options (`installation.options.option_active`) : une option cochée dans
  l'assistant active aussi les contrats récurrents, le contrôle par le parc, les achats et le
  stock, la finance Pennylane et la reprise Dolibarr.

### Corrigé
- La langue choisie ne déborde plus d'une requête sur la suivante (tests parallèles bloqués).

## [1.0.0] - 2026-12-02

### Ajouté
- Première publication en logiciel libre (AGPL-3.0) : CRM et pipeline commercial, devis et
  bons de commande, facturation via Pennylane, support (tickets, portail client, base de
  connaissances, problèmes), parc et contrats MSP, documentation clients, projets, marketplace
  d'intégrations.
- Installation par Docker Compose (`compose.yaml`) : PSA, tâches planifiées
  (`psa_planificateur`), PostgreSQL et HTTPS automatique en option (Caddy).
- Secrets lus dans des fichiers (`NOM_FILE`), un fichier par secret.
- Dossier de secrets (`PSA_SECRETS_DOSSIER`) : chaque fichier `NOM.txt` devient la variable `NOM`.
- Secrets chiffrés sur le disque par la machine (`systemd-creds`, clé liée à la puce TPM 2.0 si
  elle existe) et déchiffrés en mémoire au démarrage : outil `outils/psa-secrets`, services
  `systemd/` (compose, application et tâches sans conteneur, bac à sable strict), lecture de
  `$CREDENTIALS_DIRECTORY`. Base PostgreSQL locale sans mot de passe (socket, `peer`).
- Tout fournisseur OpenID Connect (Keycloak, Microsoft Entra ID…) : adresses `OIDC_OP_*_ENDPOINT`,
  `OIDC_RP_SCOPES` et revendication des groupes `OIDC_CLAIM_GROUPES` ; groupes, rôles et adresse lus
  dans le jeton d'identité quand l'userinfo ne les donne pas.
- SMTP en STARTTLS (`EMAIL_USE_TLS`).
- Documentation d'installation (Docker Compose, Coolify, VM sans conteneur, Kubernetes),
  référence des réglages, fournisseurs d'identité et exploitation (`docs/`).
- Base PostgreSQL décrite par `DATABASE_URL` ou par `POSTGRES_HOST`, `POSTGRES_DB`,
  `POSTGRES_USER`, `POSTGRES_PASSWORD(_FILE)`.
- Lien vers le code source sur la page de connexion et le portail client (`PSA_SOURCE_URL`), pour
  respecter l'article 13 de l'AGPL, y compris avec une version modifiée.
- Thèmes (couleurs, logos, identité des PDF) et réglages métier sans valeur propre à une société.

[Non publié]: https://github.com/fred-zapram/zapram-psa/compare/v1.1.0...HEAD
[1.1.0]: https://github.com/fred-zapram/zapram-psa/compare/v1.0.0...v1.1.0
[1.0.0]: https://github.com/fred-zapram/zapram-psa/releases/tag/v1.0.0
