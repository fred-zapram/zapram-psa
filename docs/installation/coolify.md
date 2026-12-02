# Installer avec Coolify

[Coolify](https://coolify.io) construit l'image depuis le dépôt, publie l'application derrière son
proxy (certificats compris) et lance les tâches planifiées. Ce guide suppose un serveur Coolify
v4 déjà en place.

## 1. Base de données

*+ New › Database › PostgreSQL 16*, dans le même projet et sur le même serveur que l'application.
Ne pas la publier (*Make it publicly available* décoché). Noter l'adresse interne
(`postgres://…@<uuid>:5432/postgres`) : elle contient le mot de passe, elle se déclare donc comme
secret (étape 3).

Activer les sauvegardes planifiées de la base (*Backups*, quotidiennes, vers un stockage S3 de
préférence) : voir aussi [exploitation.md](../exploitation.md).

## 2. Application

*+ New › Private Repository (with GitHub App)* ou *Public Repository*, puis :

| Réglage | Valeur |
| --- | --- |
| Build Pack | **Dockerfile** (le `Dockerfile` à la racine) |
| Branche | une étiquette de version ou `main`, selon votre politique de mise à jour |
| Ports Exposes | `8000` |
| Domains | `https://psa.example.com,https://support.example.com` |
| Health check | chemin `/sante/`, port `8000` (le `HEALTHCHECK` de l'image suffit sinon) |
| Persistent Storage | volume monté sur `/app/media` (pièces jointes et fichiers déposés) |

## 3. Variables

*Environment Variables*, en mode développeur pour coller d'un bloc les lignes de `.env.exemple`
remplies (sans les lignes `SECRET`). Chaque secret s'ajoute ensuite seul, avec la case
**Is Secret** cochée (Coolify ne l'affiche plus après) :

- `DJANGO_SECRET_KEY` (`openssl rand -base64 48`)
- `DATABASE_URL` (adresse interne de l'étape 1)
- `OIDC_RP_CLIENT_SECRET`, `EMAIL_HOST_PASSWORD`, puis selon les modules utilisés les autres
  variables marquées `SECRET` dans `.env.exemple`.

Coolify garde les secrets chiffrés dans sa base (clé `APP_KEY` du serveur Coolify) ; chiffrez
aussi le disque du serveur. Gardez la valeur de chaque secret dans votre coffre.

> Une nouvelle variable se déclare **avant** de redéployer une version qui l'utilise : le PSA
> refuse de démarrer si un réglage obligatoire manque (contrôles `psa.E***`), et le conteneur
> précédent reste en service.

## 4. Tâches planifiées

Deux façons, au choix :

- **Simple** : *Scheduled Tasks* de l'application, une seule tâche toutes les 2 minutes
  (`*/2 * * * *`) : `python manage.py psa_planificateur --une-fois`. Elle lance à chaque passage la
  relève des mails, les intégrations, les automatismes et les droits.
- **Fine** : une tâche par commande, à votre rythme :

  | Commande | Fréquence conseillée |
  | --- | --- |
  | `python manage.py support_relever_mails` | `*/2 * * * *` |
  | `python manage.py integrations_synchroniser` | `*/5 * * * *` |
  | `python manage.py support_automatismes` | `*/15 * * * *` |
  | `python manage.py droits_synchroniser` | `0 * * * *` |

## 5. Déployer et vérifier

*Deploy*. Le journal montre les migrations puis `Listening at: http://0.0.0.0:8000`. Ensuite :

- `https://psa.example.com/sante/` répond `{"etat": "ok"}` ;
- *Terminal* de l'application : `python manage.py check --deploy` ne signale aucun `psa.E***` ;
- compte de secours (même terminal) : `python manage.py createsuperuser`.

## Mettre à jour

Lire `CHANGELOG.md`, déclarer les nouvelles variables éventuelles, puis *Redeploy* (une seule
opération à la fois). En cas de problème, *Rollback* vers l'image précédente ; les migrations
ajoutées par une version restent en base, d'où la sauvegarde juste avant une mise à jour majeure.
