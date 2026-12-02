# Secrets : chiffrés sur le disque, déchiffrés en mémoire

Zapram PSA a besoin de quelques secrets pour fonctionner : clé de signature des sessions, mot de
passe de la base, secret OpenID Connect, mots de passe SMTP et IMAP, jetons des intégrations.
Cette page décrit comment ils sont protégés et comment les gérer.

## Le principe

| Où | État du secret |
| --- | --- |
| Dépôt Git, `.env`, image Docker, journaux, écrans du PSA | **Jamais présent.** |
| Disque du serveur (`/etc/credstore.encrypted/psa.<NOM>`) | **Chiffré** (AES-256-GCM), lisible par `root` seul, déchiffrable sur cette machine uniquement. |
| Mémoire vive, pendant que le service tourne | En clair, dans un dossier en mémoire réservé au service, effacé à l'arrêt. |
| Coffre de l'entreprise (1Password, Bitwarden, KeePass…) | La copie de référence, gérée par vous. |

Le chiffrement est fait par `systemd-creds`, fourni avec le système (systemd 254 ou plus : Ubuntu
24.04, Debian 13). La clé de chiffrement appartient à la machine :

- **avec une puce TPM 2.0** (physique, ou virtuelle sur une VM) : la clé est liée à la puce **et**
  à la clé de l'hôte. Une copie du disque, d'une sauvegarde ou d'un instantané ne permet pas de
  déchiffrer les secrets ailleurs. C'est la configuration recommandée ;
- **sans TPM** : la clé de l'hôte seule (`/var/lib/systemd/credential.secret`, `root` uniquement).
  Les secrets ne sont plus lisibles en clair dans les fichiers ni dans une sauvegarde des dossiers
  de l'application, mais une copie **complète** du disque contient aussi la clé : chiffrez alors
  le disque de la VM (voir « Durcir la machine »).

Un programme doit disposer de la valeur en clair au moment où il s'en sert (ouvrir la connexion à
la base, s'authentifier au SMTP) : aucun système n'y échappe. L'objectif tenu ici est qu'il n'y
ait **jamais de secret en clair sur le disque**, et que la mémoire ne soit lisible que par le
service lui-même.

## Gérer les secrets : `psa-secrets`

```sh
sudo install -m 755 outils/psa-secrets /usr/local/sbin/

sudo psa-secrets etat                           # TPM présent ? comment la machine protège les secrets
sudo psa-secrets generer DJANGO_SECRET_KEY      # tiré au hasard, jamais affiché
sudo psa-secrets generer POSTGRES_PASSWORD 32   # Docker Compose seulement
sudo psa-secrets ajouter OIDC_RP_CLIENT_SECRET  # saisie masquée : coller la valeur, Entrée
sudo psa-secrets ajouter INTEGRATION_ANNUAIRES_GOOGLE_CLE < cle.json   # secret sur plusieurs lignes
sudo psa-secrets lister                         # les noms, jamais les valeurs
sudo psa-secrets supprimer NOM
```

Le nom est celui de la variable (lignes `SECRET` de [`.env.exemple`](../.env.exemple), tableau de
[configuration.md](configuration.md)). Un secret collé au clavier ne passe ni par l'historique du
terminal ni par la liste des processus.

Après un ajout ou un changement, redémarrer le service pour qu'il relise ses secrets :

```sh
sudo systemctl restart zapram-psa            # et zapram-psa-taches sans conteneur
```

### Comment le service les reçoit

- **Docker Compose** : le service `zapram-psa` (fichier `systemd/zapram-psa-compose.service`)
  demande à systemd de déchiffrer `psa.*`, dépose le résultat dans `/run/zapram-psa/secrets`
  (mémoire vive, propriété du compte du conteneur, mode 400), puis lance le compose. Les conteneurs
  montent ce dossier en lecture seule. À l'arrêt, le dossier est effacé.
- **Sans conteneur** : les services déclarent `ImportCredential=psa.*`. systemd déchiffre chaque
  secret dans un dossier en mémoire non paginable, visible du seul service, et le PSA le lit par
  `$CREDENTIALS_DIRECTORY`.

## Activer une puce TPM virtuelle (recommandé)

| Hyperviseur | Réglage |
| --- | --- |
| Proxmox VE | VM › *Hardware › Add › TPM State*, version 2.0 (VM en UEFI/OVMF) |
| VMware vSphere | *Add New Device › Trusted Platform Module* (demande un fournisseur de clés) |
| Hyper-V | VM de génération 2 › *Sécurité › Activer le module de plateforme sécurisée* |
| KVM / libvirt | `<tpm model="tpm-crb"><backend type="emulator" version="2.0"/></tpm>` (swtpm) |

Dans la VM :

```sh
sudo apt install -y tpm2-tools
systemd-creds has-tpm2          # « yes » attendu
sudo psa-secrets etat
```

Si la puce est ajoutée **après** l'enregistrement des secrets, enregistrez-les de nouveau
(`psa-secrets ajouter`, `generer`) pour qu'ils soient liés à la puce. La puce virtuelle protège
contre la copie du disque ou d'une sauvegarde de la VM ; l'administrateur de l'hyperviseur, lui,
garde la main sur la VM entière.

## Durcir la machine

- **Chiffrer le disque** de la VM (LUKS à l'installation d'Ubuntu, ou stockage chiffré de
  l'hyperviseur) : protège aussi la base de données et les fichiers déposés, que le chiffrement
  des secrets ne couvre pas.
- **Pas d'espace d'échange en clair** : `sudo swapoff -a` et retirer la ligne `swap` de
  `/etc/fstab`, ou chiffrer l'échange. La mémoire ne doit pas être recopiée sur le disque.
- Accès `root` et groupe `docker` réservés aux administrateurs : qui administre la machine peut
  lire la mémoire des services.
- Sauvegardes chiffrées (restic et Borg chiffrent par défaut) : voir
  [exploitation.md](exploitation.md).

## Sauvegarde, restauration, changement de machine

Les fichiers chiffrés ne se déchiffrent que sur la machine qui les a créés : c'est voulu. **La
référence des secrets est votre coffre d'entreprise**, pas le serveur.

- Nouvelle machine ou restauration : réinstaller, puis `psa-secrets ajouter` pour chaque secret
  depuis le coffre. `DJANGO_SECRET_KEY` et `POSTGRES_PASSWORD` peuvent être régénérés (les sessions
  ouvertes sont fermées ; le mot de passe de la base est celui d'une base neuve avant restauration).
- Renouveler un secret (départ d'un administrateur, expiration, fuite soupçonnée) : le changer chez
  le fournisseur, `psa-secrets ajouter NOM`, redémarrer le service.

## Autres installations

| Installation | Protection des secrets |
| --- | --- |
| Coolify | Variables cochées *Is Secret*, chiffrées dans la base de Coolify ; chiffrer le disque du serveur. |
| Kubernetes | `Secret` avec chiffrement au repos activé (`EncryptionConfiguration`, KMS), ou External Secrets / Vault. |
| Essai rapide, poste de développement | Dossier `secrets/` en clair (mode 600) : acceptable pour évaluer, **pas** pour la production. |
