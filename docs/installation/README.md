# Installer Zapram PSA : choisir sa méthode

## Les méthodes

| Méthode | Pour qui | Mises à jour | Effort |
| --- | --- | --- | --- |
| [Docker Compose](docker-compose.md) | Un serveur ou une VM Linux. **Méthode recommandée.** | `docker compose pull`, puis redémarrage du service | Faible |
| [Coolify](coolify.md) | Vous gérez déjà vos applications avec Coolify | Bouton *Redeploy* | Faible |
| [VM sans conteneur](vm-sans-conteneur.md) | Politique interne sans conteneurs | `git pull`, `pip`, `migrate`, redémarrage | Moyen |
| [Kubernetes](kubernetes.md) | Un cluster existant, haute disponibilité | Nouvelle étiquette d'image | Élevé |

Toutes les méthodes font tourner le même code et les mêmes composants :

```
                 HTTPS (443)
 Navigateur ───► Proxy HTTPS ───► psa (gunicorn, port 8000) ───► PostgreSQL
                 (Caddy, Traefik…)        │
                                          ├── taches (psa_planificateur) : mails, intégrations, automatismes, droits
                                          └── volume media (fichiers déposés)
 Services externes facultatifs : fournisseur OpenID Connect (obligatoire en production), SMTP/IMAP,
 Nextcloud, 1Password Connect, Docuseal, cal.diy, Pennylane et les autres intégrations.
```

## Prérequis communs

- **Un nom DNS** pour l'application (par ex. `psa.example.com`) et, si vous ouvrez le portail
  client, un second (`support.example.com`), pointant vers le serveur ou son proxy.
- **Un fournisseur d'identité OpenID Connect** pour l'équipe : Authentik (recommandé, il gère aussi
  le portail client), Keycloak ou Microsoft Entra ID. Voir [identite.md](../identite.md).
- **Un compte SMTP** pour les e-mails sortants, et une boîte IMAP si le support relève les mails.
- **Sortie HTTPS** vers les services utilisés (`recherche-entreprises.api.gouv.fr` pour l'annuaire
  des entreprises, API des intégrations activées).

## Dimensionner le serveur

| Équipe | vCPU | Mémoire | Disque | `GUNICORN_WORKERS` |
| --- | --- | --- | --- | --- |
| Jusqu'à 10 personnes | 2 | 2 Go | 20 Go SSD | 2 |
| 10 à 30 personnes | 2 à 4 | 4 Go | 40 Go SSD | 3 à 4 |
| Au-delà | 4 et plus | 8 Go | selon les pièces jointes | 2 × vCPU + 1 |

Repères mesurés : un processus web occupe environ 120 Mo, PostgreSQL 100 à 250 Mo, la compilation
d'un PDF LaTeX pointe brièvement à 300 Mo. L'image fait environ 1,5 Go (XeLaTeX compris). Prévoyez
le double de l'espace occupé par la base et les fichiers pour les sauvegardes locales.

Système conseillé : **Ubuntu Server 24.04 LTS** (ou Debian 13), à jour, avec mises à jour de
sécurité automatiques. Pour la protection des secrets ([secrets.md](../secrets.md)) : une VM en
UEFI avec **puce TPM 2.0 virtuelle** et **disque chiffré**.

## Après l'installation, dans cet ordre

1. Se connecter avec un compte du groupe administrateurs ([identite.md](../identite.md)).
2. *Réglages* : grille des déplacements, étapes du pipeline, catalogue, politiques SLA.
3. *Réglages › Droits d'accès* : ouvrir chaque module aux bons groupes.
4. *Réglages › Importation* : reprendre clients et articles depuis un CSV.
5. *Réglages › Intégrations* : activer les connecteurs utiles (chacun a sa fiche d'aide).
6. Vérifier la protection des secrets : `sudo psa-secrets etat` ([secrets.md](../secrets.md)).
7. Mettre en place et **tester** la sauvegarde et la restauration ([exploitation.md](../exploitation.md)).
