# Développer Zapram PSA

## Poste de développement

Python 3.12, aucune base à installer : sans `DATABASE_URL` ni `POSTGRES_HOST`, le PSA utilise SQLite.

```sh
python3.12 -m venv .venv && . .venv/bin/activate
pip install -r requirements.txt
export DJANGO_DEBUG=1
python manage.py migrate
python manage.py createsuperuser        # compte local (/admin/login/)
python manage.py donnees_demo           # facultatif : données fictives, compte demo / demo-psa
python manage.py runserver              # http://127.0.0.1:8000
```

Les PDF de devis utilisent WeasyPrint (Pango) ; les propositions commerciales et la documentation
permanente demandent XeLaTeX (`texlive-xetex texlive-latex-extra texlive-lang-french
texlive-fonts-recommended texlive-plain-generic`). Sans XeLaTeX, les tests concernés sont ignorés.

## Contrôles avant de proposer une modification

```sh
DJANGO_DEBUG=1 python manage.py test --parallel 4
DJANGO_DEBUG=1 python manage.py makemigrations --check --dry-run
```

La CI (`.github/workflows/ci.yml`) refait ces contrôles, cherche les secrets (gitleaks) et les
failles connues des dépendances (pip-audit), et construit l'image.

Les tests décrivent une installation fictive (`config/env_tests.py`, chargé par `manage.py test`).
Un test ne dépend jamais d'une vraie adresse, d'un vrai nom ou d'un vrai client.

## Organisation du code

| Dossier | Contenu |
| --- | --- |
| `config/` | Réglages (tout vient des variables d'environnement), adresses, thème (`theme.py`) |
| `clients/` | Clients, sites, contacts, contrats, historique, grille de déplacement, annuaire des entreprises |
| `commercial/` | Pistes, pipeline, affaires, devis, catalogue, relances |
| `commandes/` | Bons de commande, rendez-vous (cal.diy, agenda Nextcloud) |
| `facturation/` | Échéancier, acomptes, mensualités, solde, avoirs (émis par Pennylane) |
| `annexes/` | Annexes des devis, proposition commerciale LaTeX (`annexes/latex/zapram.cls`) |
| `envois/` | Envoi des devis et factures depuis la boîte commerciale |
| `support/` | Tickets, SLA, mails, forfaits, base de connaissances, portail client, problèmes |
| `chrono/` | Chrono de travail rattachable à toute fiche |
| `parc/` | Appareils des clients et périmètre des contrats d'infogérance |
| `documentation/` | Documentation permanente, secrets 1Password Connect, génération LaTeX |
| `projets/` | Projets, tâches, modèles, temps passé |
| `droits/` | Modules ouverts selon les groupes du fournisseur d'identité |
| `comptes/` | Connexion OpenID Connect, contrôles système `psa.*`, sonde `/sante/` |
| `integrations/`, `integrations_<code>/` | Marketplace et connecteurs ([guide](../integrations/README.md)) |
| `espace/` | Écrans de travail, commandes `donnees_demo` et `psa_planificateur` |
| `static/zapram/`, `static/themes/` | Système de design (`crm.css`, `crm.js`, polices) et thèmes |
| `conteneur/` | Script de démarrage de l'image, Caddyfile du compose |
| `systemd/` | Services systemd : compose avec secrets chiffrés, application et tâches sans conteneur |
| `outils/` | `psa-secrets` (secrets chiffrés), `psa-manage` (administration sans conteneur), garde-fou de l'export public |

## Conventions

- Français partout : code, interface, commentaires, messages de commit.
- Un réglage qui change d'une installation à l'autre devient une variable d'environnement à valeur
  neutre, documentée dans `.env.exemple` et [docs/configuration.md](configuration.md).
- Un secret n'est jamais en base, à l'écran ni dans un journal : variable d'environnement, fichier
  (`psa-secrets`, `PSA_SECRETS_DOSSIER`, `NOM_FILE`) ou 1Password.
- Nouvel écran : étendre `espace/base.html`, réutiliser les classes de `crm.css` et les balises de
  `espace/templatetags/espace.py`.
- Nouveau module de la barre latérale : une ligne dans `droits/modules.py`.

## Publier une version

1. Mettre à jour `CHANGELOG.md` (section « Non publié » renommée en numéro de version).
2. Étiqueter : `git tag -s v1.2.0 && git push origin v1.2.0`.
3. Le workflow `image.yml` publie `ghcr.io/fred-zapram/zapram-psa:1.2.0`, `1.2` et `latest`,
   avec provenance et liste des composants (SBOM).
