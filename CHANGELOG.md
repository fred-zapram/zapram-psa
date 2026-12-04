# Journal des versions

Le format suit [Keep a Changelog](https://keepachangelog.com/fr/1.1.0/) et les numéros de
version suivent le [versionnage sémantique](https://semver.org/lang/fr/).

## [Non publié]

### Ajouté
- Options activables à l'installation par `PSA_OPTIONS` (liste de codes, vide par défaut).
- Option `pennylane` : finance complète via Pennylane, en lecture seule (Pennylane fait foi) :
  trésorerie (soldes des comptes, opérations des 4 derniers mois, opérations à justifier),
  factures fournisseurs (reste à payer, échéance, statut de paiement), mandats de prélèvement
  SEPA et GoCardless sur la fiche client avec demande de mandat envoyée par Pennylane, alerte
  impayés sur les tickets et les propositions, export FEC pour le cabinet (administrateurs),
  TVA intracommunautaire et contacts de facturation envoyés avec le client.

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
