# Zapram PSA : image du conteneur (Docker Compose, Coolify, Kubernetes).
FROM python:3.12-slim

LABEL org.opencontainers.image.title="Zapram PSA" \
      org.opencontainers.image.description="PSA libre : CRM, devis, support, documentation clients et projets" \
      org.opencontainers.image.licenses="AGPL-3.0-or-later"

ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 PIP_NO_CACHE_DIR=1
WORKDIR /app

# Pango et HarfBuzz : mise en page des PDF de devis (WeasyPrint).
# XeLaTeX : proposition commerciale en PDF (app annexes).
RUN apt-get update \
 && apt-get install -y --no-install-recommends libpango-1.0-0 libpangoft2-1.0-0 libharfbuzz-subset0 fonts-dejavu-core \
      texlive-xetex texlive-latex-extra texlive-lang-french texlive-fonts-recommended texlive-plain-generic fontconfig \
 && fc-cache -f && rm -rf /var/lib/apt/lists/*

COPY requirements.txt .
RUN pip install -r requirements.txt

COPY . .
# Polices des PDF (Inter, Montserrat, licence OFL) pour XeLaTeX.
RUN mkdir -p /usr/local/share/fonts/psa && cp annexes/latex/polices/*.ttf /usr/local/share/fonts/psa/ && fc-cache -f
# Fichiers statiques servis par WhiteNoise (clé factice : seule la collecte en a besoin).
RUN DJANGO_SECRET_KEY=collecte python manage.py collectstatic --noinput

RUN useradd --uid 10001 --no-create-home crm && mkdir -p /app/media && chown -R crm /app
USER crm
# Le compte crm n'a pas de dossier personnel : Fontconfig (WeasyPrint, XeLaTeX) range son cache
# dans /tmp, sinon il redécouvre les polices à chaque PDF (« No writable cache directories »).
ENV XDG_CACHE_HOME=/tmp/cache

EXPOSE 8000
HEALTHCHECK --interval=30s --timeout=5s --start-period=30s --retries=3 \
  CMD python -c "import urllib.request,sys; sys.exit(0 if urllib.request.urlopen('http://127.0.0.1:8000/sante/', timeout=4).status == 200 else 1)"

# Migrations au démarrage, puis gunicorn (GUNICORN_WORKERS, 2 par défaut : ~250 Mo de mémoire).
CMD ["sh", "conteneur/demarrer.sh"]
