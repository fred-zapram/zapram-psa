# Assistant d'installation

Au premier lancement, un administrateur qui ouvre le PSA arrive sur l'assistant d'installation.
Il décrit l'installation en sept étapes, toutes facultatives :

| Étape | Contenu | Rangé |
| --- | --- | --- |
| Société | Nom et sigle affichés dans l'interface, les e-mails, les devis, le portail et les PDF ; devise principale (EUR, USD, GBP, CHF, CAD) | en base |
| Charte graphique | Six couleurs et quatre logos importés (SVG, PNG, JPEG, WebP, 2 Mo au plus) | en base |
| Identité | Authentik, Keycloak, Microsoft Entra ID, Google Workspace, autre OpenID Connect, ou comptes locaux | en base (choix) |
| Proxy | Caddy (fourni), Traefik, Nginx, Nginx Proxy Manager, HAProxy, autre | en base (choix) |
| Agenda et rendez-vous | Prise de rendez-vous (Cal.diy…) et agenda de l'équipe (Nextcloud…) | en base (choix) |
| Fichiers | Nextcloud, Infomaniak kDrive, Dropbox, NAS Synology (SMB), Google Drive, OneDrive | en base (choix) |
| Options | Modules facultatifs (contrats récurrents, contrôle du parc, achats et stock, Pennylane, reprise Dolibarr) | en base |

Chaque étape a deux boutons : **Enregistrer et continuer** et **Passer**. Une étape passée reste
signalée dans *Réglages › Installation* et sur le tableau de bord des administrateurs, jusqu'à ce
qu'elle soit faite. **Terminer plus tard** ferme l'assistant sans rien perdre.

## Ce qui reste dans l'environnement

Les adresses, identifiants et secrets (clé OpenID, mot de passe Nextcloud, jetons…) ne passent
jamais par l'écran : l'assistant affiche les variables à déclarer pour le choix fait, puis le PSA
les lit au redémarrage, comme avant. Il signale aussi ce qu'il détecte déjà sur le serveur (par
exemple « Détecté sur le serveur : Authentik »). Un choix marqué « bientôt » est enregistré, et son
connecteur arrive dans une prochaine version.

## Priorités entre l'écran et l'environnement

- **Nom, sigle, couleurs, logos** : la valeur saisie dans l'assistant l'emporte ; vide, le PSA
  garde `PSA_SOCIETE_NOM` et le thème `PSA_THEME`.
- **Options** : une option est active si elle est cochée dans l'assistant **ou** déclarée dans
  `PSA_OPTIONS`. Une option de `PSA_OPTIONS` apparaît cochée et verrouillée à l'écran.
- `PSA_ASSISTANT=0` n'ouvre plus l'assistant au lancement (installation entièrement décrite par
  l'environnement). La page *Réglages › Installation* reste accessible.

## Pour les développeurs

```python
from installation.options import option_active
from installation.technos import choix

if option_active("contrats_recurrents"):   # PSA_OPTIONS ou case de l'assistant
    ...
if choix("fichiers") == "kdrive":          # choix de l'assistant, sinon détection (NEXTCLOUD_URL…)
    ...
```

Ajouter une technologie ou une option : une ligne dans `installation/catalogue.py`.

Les logos importés sont rangés en base et servis par `/installation/logo/<clé>/` (sur le PSA et
le portail client) : aucun réglage du serveur web ni volume supplémentaire. Les PDF en lisent
une copie sur disque.
