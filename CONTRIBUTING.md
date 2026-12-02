# Contribuer à Zapram PSA

Merci de votre intérêt ! Zapram PSA est un logiciel libre sous licence AGPL-3.0 : en proposant une
contribution, vous acceptez qu'elle soit publiée sous cette licence.

## Avant de commencer

- Pour un bogue, ouvrez un ticket avec les étapes pour le reproduire, ce que vous attendiez et ce
  qui s'est passé (version, mode d'installation).
- Pour une nouveauté importante, ouvrez d'abord un ticket pour en discuter.
- Une faille de sécurité ne se signale **jamais** dans un ticket public : voir [SECURITY.md](SECURITY.md).

## Environnement de développement

```sh
python3.12 -m venv .venv && . .venv/bin/activate
pip install -r requirements.txt
DJANGO_DEBUG=1 python manage.py migrate
DJANGO_DEBUG=1 python manage.py donnees_demo      # facultatif : données fictives, compte demo / demo-psa
DJANGO_DEBUG=1 python manage.py runserver
```

## Règles du projet

- **Langue** : le code, l'interface, les commentaires et la documentation sont en français.
- **Aucune donnée réelle** : ni adresse, ni nom, ni client, ni domaine d'une vraie installation dans
  le code, les tests ou la documentation. Les tests décrivent une société fictive (voir
  `config/env_tests.py`).
- **Aucun secret** dans le dépôt : les secrets passent par des variables d'environnement ou des
  fichiers (`NOM_FILE`), jamais par le code ni par `.env`.
- **Réglages** : tout ce qui change d'une installation à l'autre devient une variable
  d'environnement avec une valeur par défaut neutre, documentée dans `.env.exemple`.
- **Tests** : chaque changement vient avec ses tests. Avant de proposer :

```sh
DJANGO_DEBUG=1 python manage.py test --parallel 4
DJANGO_DEBUG=1 python manage.py makemigrations --check --dry-run
```

## Proposer une modification

1. Créez une branche depuis `main`.
2. Des commits courts, au message clair (en français).
3. Ouvrez une demande de fusion (pull request) qui explique le besoin, le changement et la façon
   de le vérifier. Les contrôles automatiques doivent être verts.
