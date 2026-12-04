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
- Interface multilingue : français, anglais britannique (`en-gb`) et anglais américain (`en-us`),
  avec les formats de date, d'heure et de nombre de chacun. Langue par défaut de l'installation
  par `PSA_LANGUE`, choix personnel en bas du menu et sur la page de connexion
  ([docs/langues.md](docs/langues.md)). Premiers écrans traduits : menu et connexion.
- Écrans Commerce et Relation client en anglais : clients, contacts, contrats, pipeline, pistes,
  devis, relances, catalogue, bons de commande, facturation, envois et proposition commerciale.
  Les documents et mails aux clients suivent la langue de l'installation.
- Support, portail client, parc et contrats MSP, prise en main à distance, visio, chrono,
  documentation et projets en anglais, mails aux clients compris. Les noms des champs des
  formulaires se traduisent aussi, sans migration.
- Réglages en anglais : droits d'accès, importation CSV et les 18 intégrations (fiches,
  écrans, messages de test et de synchronisation, panneaux des fiches clients). Les textes des
  scripts suivent aussi la langue choisie.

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
