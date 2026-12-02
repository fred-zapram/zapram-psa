#!/bin/sh
# Démarrage du conteneur Zapram PSA : migrations, thème maison éventuel, puis gunicorn.
set -e
python manage.py migrate --noinput
# Un thème rangé hors de l'image (PSA_THEMES_DOSSIER) doit être collecté au démarrage.
if [ -n "$PSA_THEMES_DOSSIER" ]; then
  python manage.py collectstatic --noinput --verbosity 0
fi
exec gunicorn config.wsgi --bind 0.0.0.0:8000 --workers "${GUNICORN_WORKERS:-2}" --timeout 60 --access-logfile -
