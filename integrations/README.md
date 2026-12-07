# Marketplace des intégrations : écrire un connecteur

*Réglages › Intégrations* (`/reglages/integrations/`, administrateurs) liste les connecteurs, avec un
interrupteur, un écran de configuration, un test de connexion, les synchronisations et leur journal.

## 1. Une app Django par connecteur

Dossier à la racine du dépôt : `integrations_<code>/` (ex. `integrations_pennylane/`, avec `__init__.py`
et `apps.py`). `config/settings.py` l'ajoute tout seul à `INSTALLED_APPS` : ne touchez ni aux réglages
ni à `config/urls.py`. Vos modèles, migrations, gabarits (`templates/integrations_<code>/…` dans l'app)
et commandes vivent dans votre app.

## 2. Le connecteur : `integrations_<code>/connecteur.py`

Importé au démarrage. Voir l'exemple complet en tête de `integrations/base.py`.

```python
from integrations.base import Champ, Connecteur, ErreurConnecteur, Secret, Synchro
from integrations.registre import enregistrer

@enregistrer
class Mosyle(Connecteur):
    code = "mosyle"                    # [a-z0-9_], unique
    nom = "Mosyle"
    editeur = "Mosyle"
    categorie = "Appareils Apple"      # regroupe les cartes
    description = "Parc Apple des clients sur leur fiche."
    icone = "integration"              # icône du PSA, ou logo = "integrations_mosyle/logo.svg" (static)
    site = "https://mosyle.com"
    aide = "Où trouver la clé d'API…"  # en tête de l'écran de configuration
    module = "support"                 # module (droits) qui ouvre les écrans et le panneau client
    champs = (Champ("url_api", "Adresse de l'API", type="url", obligatoire=True, defaut="https://…"),)
    secrets = (Secret("jeton", "Jeton d'API"),)
    synchros = (Synchro("appareils", "Appareils", sens="entrant", intervalle=60),)
    urls = "integrations_mosyle.urls"  # facultatif, monté sous /integrations/mosyle/
    menu = (("Appareils", "mosyle_appareils"),)            # liens sur l'écran de configuration
    panneau_client = "integrations_mosyle/panneau.html"   # facultatif, sur la fiche client
    panneau_ticket = None              # facultatif, colonne de droite de la fiche ticket (voir RustDesk)

    def tester_connexion(self):
        ...  # renvoie "Connecté à …" ou lève ErreurConnecteur("message en français")

    def synchroniser(self, action, journal):
        ...  # journal.cree(), journal.maj(), journal.ignore(), journal.erreur("…"), journal.note("…")

    def contexte_client(self, client, request):
        return {"appareils": ...}  # None : panneau masqué pour ce client
```

- **Champs** (`Champ`) : réglages ordinaires, en base, modifiables à l'écran. Types : `texte`, `url`,
  `nombre`, `case`, `choix` (avec `choix=((valeur, libellé), …)`), `email`. Lecture : `self.reglage("url_api")`
  (renvoie `defaut` si vide).
- **Secrets** (`Secret`) : JAMAIS en base ni à l'écran. Variable d'environnement
  `INTEGRATION_<CODE>_<SECRET>` (ex. `INTEGRATION_MOSYLE_JETON`), rangée dans le
  coffre à secrets de l'exploitant, déclarée comme variable secrète (ou `INTEGRATION_<CODE>_<SECRET>_FILE`
  pointant vers un fichier) puis redémarrage. Lecture : `self.secret("jeton")`, qui lève `ErreurConfiguration` s'il manque.
  L'écran affiche seulement « présent / absent », le nom de variable et le nom du fichier du coffre.
- Un connecteur ne s'active pas tant qu'un champ ou secret obligatoire manque (`manquants()`).
- **Appels HTTP** : `self.requete("GET", url, jeton=…, entetes={"X-API-Key": …}, params=…, json_corps=…,
  donnees=…, auth_basique=(id, mdp))` renvoie le JSON décodé, et traduit 401/403/429/réseau en
  `ErreurConnecteur` lisible.

## 3. Interrupteur, journal, liens

- `integrations.registre` : `est_actif("mosyle")`, `actif("mosyle")` (instance ou `None`), `actifs()`, `connecteur(code)`.
- Ne lancez pas une synchro à la main : `integrations.execution.lancer(connecteur, action, par=user)`
  écrit le journal (`JournalSynchro` : début, fin, origine, sens, statut ok/partiel/erreur, compteurs,
  détails), met à jour l'état et refuse si le connecteur est désactivé ou si la même synchro tourne déjà.
  Un événement reçu (webhook) : créez une ligne `JournalSynchro(origine="evenement", …)`.
- `integrations.models.LienExterne` : correspondance générique objet distant ↔ client du PSA
  (`integration`, `genre`, `id_externe`, `libelle`, `client`, `donnees`, `vu_le`), unique par
  (`integration`, `genre`, `id_externe`). Utilisez-le pour « client Pennylane », « site UniFi »… ;
  créez un modèle à vous seulement pour des données riches (appareils, alertes).

## 4. Écrans et droits

- `/integrations/<code>/…` (vos `urls`) : `integrations.middleware` renvoie 404 si le connecteur est
  désactivé (sauf administrateurs) et 403 si le module du connecteur est fermé au compte.
  Étendez `espace/base.html`, classes de `static/zapram/crm.css`.
- Panneau de la fiche client : votre gabarit reçoit `client`, `connecteur` et le dict de
  `contexte_client`. Il doit produire un `<section class="panneau">…</section>`. Une exception dans le
  panneau est attrapée et la fiche reste lisible.
- Panneau de la fiche ticket (`panneau_ticket` + `contexte_ticket(ticket, request)`) : même principe,
  le gabarit reçoit `t` (le ticket). Exemple : `prise_en_main.outils.ConnecteurDistance`, base commune
  de RustDesk, TeamViewer et AnyDesk (un logiciel de prise en main de plus = une classe de 20 lignes).
- La configuration (`/reglages/integrations/<code>/`) reste réservée aux administrateurs.
- Bloc de la fiche de configuration (`bloc_reglages` + `contexte_reglages(request)`) : gabarit inclus
  dans la colonne de gauche, qui reçoit `c` et `bloc`. Ses écrans d'administration se déclarent dans
  `urls_reglages`, montés sous `/reglages/integrations/<code>/` (protégez-les avec
  `integrations.views.administrateur`). Exemple : le tableau « Clés API UniFi » (`integrations_unifi`),
  dont les clés sont chiffrées par `integrations.chiffrement`.

## 5. Tâche planifiée

Une seule tâche planifiée pour tous les connecteurs : `python manage.py integrations_synchroniser`
toutes les 5 minutes (`*/5 * * * *`). Elle lance les synchros des connecteurs activés dont
l'`intervalle` (minutes) est écoulé. À la main : `integrations_synchroniser mosyle --action appareils`.

## 6. Tests

`from integrations.tests.outils import ConnecteurFactice` et `override_settings(INTEGRATIONS_SYNCHRO_EN_FOND=False)`
pour que les boutons lancent la synchro dans la requête.

## Évènements du PSA

Un connecteur peut réagir à ce qui se passe dans le PSA en redéfinissant `sur_evenement(self, nom, donnees)`
(voir `integrations/evenements.py` et le connecteur Slack). Évènements publiés : `ticket_cree` (ticket),
`ticket_escalade` (ticket, motif, auteur). Une erreur du connecteur est journalisée, jamais remontée.

## Outils de visio

Un outil de visio hérite de `visio.outils.ConnecteurVisio` et écrit `creer_reunion(sujet, debut=None,
duree_min=None)` qui renvoie `(identifiant, lien)` ; ajouter son code à `visio.models.OUTILS`. Le panneau
« Visio » du ticket et le bouton des rendez-vous sont partagés (voir Nextcloud Talk et Zoom).
