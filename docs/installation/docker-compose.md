# Installer avec Docker Compose (méthode recommandée)

Ce guide part d'une VM **Ubuntu Server 24.04 LTS** neuve (idéalement en UEFI, avec une puce TPM 2.0
virtuelle et un disque chiffré : voir [secrets.md](../secrets.md)) et aboutit à un PSA en HTTPS, avec ses
tâches planifiées, sa base PostgreSQL et ses sauvegardes. Comptez 30 minutes, hors réglage du
fournisseur d'identité.

Le `compose.yaml` lance quatre services :

| Service | Rôle |
| --- | --- |
| `psa` | L'application (gunicorn). Applique les migrations à chaque démarrage. |
| `taches` | Les tâches planifiées (`psa_planificateur`) : relève des mails toutes les 2 min, intégrations toutes les 5 min, automatismes du support toutes les 15 min, droits toutes les heures. |
| `db` | PostgreSQL 16, données dans le volume `db`. |
| `caddy` | Profil `https`, facultatif : certificats Let's Encrypt, redirection HTTP vers HTTPS, en-têtes de sécurité. |

## 1. Préparer la VM

Connecté en SSH avec un compte qui a `sudo` :

```sh
sudo apt update && sudo apt full-upgrade -y
sudo apt install -y unattended-upgrades git curl openssl
sudo dpkg-reconfigure -f noninteractive unattended-upgrades   # mises à jour de sécurité automatiques
sudo timedatectl set-timezone Europe/Paris

# Pare-feu : SSH, HTTP (certificats) et HTTPS seulement
sudo ufw allow OpenSSH && sudo ufw allow 80/tcp && sudo ufw allow 443
sudo ufw --force enable
```

Durcir SSH si ce n'est pas déjà fait : connexion par clé uniquement (`PasswordAuthentication no`
dans `/etc/ssh/sshd_config.d/`), pas de connexion directe de `root`.

> Docker publie ses ports en contournant `ufw`. Le `compose.yaml` n'ouvre le port 8000 que sur
> `127.0.0.1` ; seuls 80 et 443 (Caddy) sont exposés.

## 2. Installer Docker (dépôt officiel)

```sh
sudo install -m 0755 -d /etc/apt/keyrings
sudo curl -fsSL https://download.docker.com/linux/ubuntu/gpg -o /etc/apt/keyrings/docker.asc
echo "deb [arch=$(dpkg --print-architecture) signed-by=/etc/apt/keyrings/docker.asc] \
https://download.docker.com/linux/ubuntu $(. /etc/os-release && echo "$VERSION_CODENAME") stable" \
  | sudo tee /etc/apt/sources.list.d/docker.list > /dev/null
sudo apt update && sudo apt install -y docker-ce docker-ce-cli containerd.io docker-compose-plugin
sudo usermod -aG docker "$USER"     # puis se déconnecter et se reconnecter
docker compose version              # vérifie : v2 ou plus
```

## 3. DNS

Créer chez votre hébergeur DNS un enregistrement `A` (et `AAAA` en IPv6) vers l'adresse publique
de la VM pour `psa.example.com` et, si le portail client est utilisé, `support.example.com`.
Vérifier : `dig +short psa.example.com`. Les certificats ne s'obtiennent que si ces noms pointent
déjà vers la VM et que le port 80 est joignable depuis Internet.

Derrière un proxy existant (pare-feu, relais), n'utilisez pas le profil `https` : faites pointer
votre proxy vers `127.0.0.1:8000` (ou réglez `PSA_PORT`) en transmettant `X-Forwarded-Proto` et
`Host`.

## 4. Récupérer le PSA

```sh
sudo mkdir -p /opt/zapram-psa && sudo chown "$USER": /opt/zapram-psa
git clone --branch v1.0.0 https://github.com/fred-zapram/zapram-psa.git /opt/zapram-psa    # une version précise, jamais main
cd /opt/zapram-psa
```

L'image publiée est utilisée par défaut (`PSA_IMAGE`). Pour la construire sur place :
`docker compose build`.

## 5. Réglages

```sh
cp .env.exemple .env
chmod 600 .env
nano .env
```

Au minimum : `PSA_SOCIETE_NOM`, `DJANGO_ALLOWED_HOSTS`, `PSA_DOMAINE` (et `PSA_DOMAINE_PORTAIL`),
le fournisseur d'identité (`OIDC_*`), le SMTP (`EMAIL_*`), `SUPPORT_EMAIL`. Chaque variable est
décrite dans [configuration.md](../configuration.md). **Aucun mot de passe dans `.env`.**

## 6. Secrets : chiffrés sur le disque

Aucun secret n'est écrit en clair sur le disque : chacun est chiffré par la machine
(`systemd-creds`, clé liée à la puce TPM 2.0 si la VM en a une) et déchiffré en mémoire au
démarrage du service. Le détail et les recommandations (puce TPM virtuelle, chiffrement du disque)
sont dans [secrets.md](../secrets.md).

```sh
sudo install -m 755 outils/psa-secrets /usr/local/sbin/
sudo psa-secrets etat                            # comment cette machine protège les secrets

sudo psa-secrets generer DJANGO_SECRET_KEY       # tirés au hasard, jamais affichés
sudo psa-secrets generer POSTGRES_PASSWORD 32

# Secrets fournis par vos services : saisie masquée, coller la valeur puis Entrée
sudo psa-secrets ajouter OIDC_RP_CLIENT_SECRET
sudo psa-secrets ajouter EMAIL_HOST_PASSWORD
sudo psa-secrets ajouter SUPPORT_IMAP_MOT_DE_PASSE    # si le support relève une boîte

sudo psa-secrets lister                          # les noms, jamais les valeurs
```

Les secrets possibles sont marqués `SECRET` dans `.env.exemple`. Gardez la valeur de ceux que vous
collez dans le coffre de l'entreprise (1Password, Bitwarden, KeePass) : les fichiers chiffrés ne
se déchiffrent que sur cette machine.

`.env` contient déjà les deux lignes qui vont avec : le dossier en mémoire où systemd dépose les
secrets déchiffrés, et Caddy pour le HTTPS (à retirer derrière un proxy existant) :

```ini
PSA_SECRETS_HOTE=/run/zapram-psa/secrets
COMPOSE_PROFILES=https
```

## 7. Démarrer

Le PSA est lancé par un service systemd, qui déchiffre les secrets puis démarre le compose, à
chaque démarrage de la machine :

```sh
sudo cp systemd/zapram-psa-compose.service /etc/systemd/system/zapram-psa.service
sudo systemctl daemon-reload
sudo systemctl enable --now zapram-psa       # premier lancement : télécharge les images
docker compose ps                            # psa et db « healthy », taches et caddy « running »
docker compose logs -f psa                   # migrations puis « Listening at: http://0.0.0.0:8000 »
```

Derrière un proxy existant, retirer `COMPOSE_PROFILES=https` de `.env` (Caddy n'est pas lancé).

Par la suite : `sudo systemctl restart zapram-psa` (après un changement de `.env` ou d'un secret),
`sudo systemctl stop zapram-psa` (arrêt ; les secrets déchiffrés sont effacés de la mémoire).

> **Essai rapide sans chiffrement** (évaluation seulement) : commenter `PSA_SECRETS_HOTE` dans
> `.env`, créer `secrets/DJANGO_SECRET_KEY.txt` et `secrets/POSTGRES_PASSWORD.txt` comme indiqué en tête de
> `compose.yaml`, puis `docker compose up -d`.

## 8. Vérifier

```sh
curl -fsS https://psa.example.com/sante/                          # {"etat": "ok"}
docker compose exec psa python manage.py check --deploy             # aucun psa.E***
docker compose logs --tail 20 taches                                # « terminé » pour chaque tâche
```

`check --deploy` signale `security.W004` (HSTS) et `security.W008` (redirection HTTPS) : c'est
attendu, Caddy envoie l'en-tête HSTS et redirige HTTP vers HTTPS. Sans Caddy, réglez
`DJANGO_HSTS_SECONDES` et `DJANGO_REDIRECTION_HTTPS` si votre proxy ne le fait pas.

Ouvrir `https://psa.example.com` : la page de connexion porte le nom de votre société.

Compte de secours (si le fournisseur d'identité est indisponible), à garder dans le coffre :

```sh
docker compose exec psa python manage.py createsuperuser
```

Il se connecte par le formulaire de `https://psa.example.com/connexion/`, sous le bouton du fournisseur.

## 9. Sauvegardes

À mettre en place avant d'y saisir des données : voir [exploitation.md](../exploitation.md).
Le minimum, chaque nuit :

```sh
docker compose exec -T db pg_dump -U psa -Fc psa > /var/backups/psa-$(date +%F).dump
```

## Mettre à jour

```sh
cd /opt/zapram-psa
/usr/local/sbin/psa-sauvegarde               # voir exploitation.md
git fetch --tags && git checkout v1.1.0      # lire CHANGELOG.md avant
docker compose pull
sudo systemctl restart zapram-psa
docker compose logs --tail 50 psa            # migrations appliquées, puis gunicorn
```

Les migrations s'appliquent au démarrage. Si `outils/psa-secrets` ou le fichier du service ont
changé (le CHANGELOG le signale), les recopier comme aux étapes 6 et 7.

## Dépannage

| Symptôme | Cause probable |
| --- | --- |
| `psa` redémarre en boucle, `psa.E001` dans les journaux | `DJANGO_ALLOWED_HOSTS` vide ou limité à `localhost` |
| `zapram-psa.service` échoue, « aucun secret » | Aucun secret enregistré : `sudo psa-secrets lister`, puis étape 6 |
| `DJANGO_SECRET_KEY doit être défini` | `PSA_SECRETS_HOTE` absent de `.env`, ou compose lancé à la main avant le service : `sudo systemctl restart zapram-psa` |
| Pas de certificat, erreur TLS | DNS pas encore propagé ou port 80 fermé ; voir `docker compose logs caddy` |
| Erreur 400 « Bad Request » | Nom absent de `DJANGO_ALLOWED_HOSTS` |
| Erreur CSRF à l'envoi d'un formulaire | Proxy qui ne transmet pas `X-Forwarded-Proto: https`, ou `DJANGO_CSRF_TRUSTED_ORIGINS` incomplet |
| Les mails du support n'arrivent pas en tickets | `docker compose logs taches` : message de `support_relever_mails` |
