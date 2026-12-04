# Installer sur une VM Ubuntu, sans conteneur

Pour les environnements où Docker n'est pas souhaité. Le PSA tourne sous un compte système dédié,
avec deux services systemd durcis (application et tâches planifiées), PostgreSQL et Caddy installés
depuis les paquets. Les secrets sont chiffrés sur le disque. Testé sur **Ubuntu Server 24.04 LTS** (Python 3.12 fourni).

Préparer d'abord la VM comme à l'étape 1 de [docker-compose.md](docker-compose.md#1-préparer-la-vm)
(mises à jour, pare-feu, SSH) et le DNS (étape 3).

## 1. Paquets

```sh
sudo apt install -y python3.12-venv python3-dev build-essential git postgresql \
  libpango-1.0-0 libpangoft2-1.0-0 libharfbuzz-subset0 fonts-dejavu-core fontconfig \
  texlive-xetex texlive-latex-extra texlive-lang-french texlive-fonts-recommended texlive-plain-generic
```

XeLaTeX (environ 1 Go) sert aux propositions commerciales et à la documentation permanente en PDF.

## 2. Base de données

```sh
sudo useradd --system --home /opt/zapram-psa --shell /usr/sbin/nologin psa
sudo -u postgres createuser psa
sudo -u postgres createdb -O psa psa
```

Le PSA se connecte à PostgreSQL par le socket local, authentifié par son compte système
(`peer`) : **il n'y a pas de mot de passe de base de données**, donc rien à protéger ni à
renouveler. PostgreSQL n'écoute que sur `localhost` par défaut : n'y changez rien.

## 3. Code

```sh
sudo git clone --branch v1.1.0 https://github.com/fred-zapram/zapram-psa.git /opt/zapram-psa
sudo chown -R psa: /opt/zapram-psa
cd /opt/zapram-psa
sudo -u psa python3.12 -m venv .venv
sudo -u psa .venv/bin/pip install -r requirements.txt
sudo install -d -o psa -g psa -m 750 /var/lib/zapram-psa /var/lib/zapram-psa/media
sudo mkdir -p /usr/local/share/fonts/psa && sudo cp annexes/latex/polices/*.ttf /usr/local/share/fonts/psa/ && sudo fc-cache -f
sudo install -m 755 outils/psa-secrets outils/psa-manage /usr/local/sbin/
```

## 4. Réglages et secrets

```sh
sudo install -d -m 755 /etc/zapram-psa
sudo install -m 640 -g psa .env.exemple /etc/zapram-psa/psa.env
sudo nano /etc/zapram-psa/psa.env
```

Compléter, en plus des réglages décrits dans [configuration.md](../configuration.md) :

```ini
POSTGRES_HOST=/var/run/postgresql
POSTGRES_DB=psa
POSTGRES_USER=psa
DJANGO_MEDIA_ROOT=/var/lib/zapram-psa/media
```

> `psa.env` est lu par systemd (`EnvironmentFile`) : une ligne `NOM=valeur`, sans guillemets ni
> espaces autour de `=`. Il ne contient aucun secret.

Les secrets sont **chiffrés sur le disque** par la machine et déchiffrés en mémoire pour les seuls
services du PSA ([secrets.md](../secrets.md)) :

```sh
sudo psa-secrets etat                            # comment cette machine protège les secrets
sudo psa-secrets generer DJANGO_SECRET_KEY       # tiré au hasard, jamais affiché
sudo psa-secrets ajouter OIDC_RP_CLIENT_SECRET   # saisie masquée : coller, puis Entrée
sudo psa-secrets ajouter EMAIL_HOST_PASSWORD
sudo psa-secrets lister
```

Les commandes d'administration passent par `psa-manage`, qui lance `manage.py` comme le service
lui-même (compte `psa`, mêmes réglages, mêmes secrets déchiffrés en mémoire) :

```sh
sudo psa-manage migrate
sudo psa-manage collectstatic --noinput
sudo psa-manage check --deploy               # aucun psa.E***
```

## 5. Services systemd

Deux services, fournis dans `systemd/` : l'application (gunicorn sur `127.0.0.1:8000`) et les
tâches planifiées. Ils tournent sous le compte `psa`, dans un bac à sable strict (système de
fichiers en lecture seule, aucun privilège, appels système filtrés ; note
`systemd-analyze security` : 1,3 « OK »).

```sh
sudo cp systemd/zapram-psa.service systemd/zapram-psa-taches.service /etc/systemd/system/
sudo systemctl daemon-reload
sudo systemctl enable --now zapram-psa zapram-psa-taches
systemctl status zapram-psa zapram-psa-taches
curl -fsS http://127.0.0.1:8000/sante/          # {"etat": "ok"}
```

Nombre de processus web : `--workers` dans `ExecStart` (par un `systemctl edit zapram-psa`).

## 6. HTTPS avec Caddy

```sh
sudo apt install -y caddy
```

`/etc/caddy/Caddyfile` :

```
psa.example.com, support.example.com {
	encode zstd gzip
	header {
		Strict-Transport-Security "max-age=31536000"
		X-Content-Type-Options "nosniff"
		Referrer-Policy "same-origin"
		-Server
	}
	reverse_proxy 127.0.0.1:8000
}
```

`sudo systemctl reload caddy`, puis ouvrir `https://psa.example.com`.

## Mettre à jour

```sh
cd /opt/zapram-psa
sudo -u psa git fetch --tags && sudo -u psa git checkout v1.1.0        # lire CHANGELOG.md avant
sudo -u psa .venv/bin/pip install -r requirements.txt
sudo install -m 755 outils/psa-secrets outils/psa-manage /usr/local/sbin/
sudo cp systemd/zapram-psa.service systemd/zapram-psa-taches.service /etc/systemd/system/ && sudo systemctl daemon-reload
sudo psa-manage migrate && sudo psa-manage collectstatic --noinput
sudo systemctl restart zapram-psa zapram-psa-taches
```

Journaux : `journalctl -u zapram-psa -u zapram-psa-taches -f`. Compte de secours :
`sudo psa-manage createsuperuser`.
