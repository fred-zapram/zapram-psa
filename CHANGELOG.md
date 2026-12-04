# Journal des versions

Le format suit [Keep a Changelog](https://keepachangelog.com/fr/1.1.0/) et les numéros de
version suivent le [versionnage sémantique](https://semver.org/lang/fr/).

## [Non publié]

### Ajouté
- Options activées à l'installation par la variable `PSA_OPTIONS` (liste séparée par des
  virgules, vide par défaut). Une option absente garde ses tables mais masque écrans et tâches.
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

[Non publié]: https://github.com/fred-zapram/zapram-psa/compare/v1.0.0...HEAD
[1.0.0]: https://github.com/fred-zapram/zapram-psa/releases/tag/v1.0.0
