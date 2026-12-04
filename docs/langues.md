# Langues de Zapram PSA

Zapram PSA parle français, anglais britannique (`en-gb`) et anglais américain (`en-us`).

## Qui choisit la langue

1. **Chaque personne** choisit la sienne en bas du menu (ou sur la page de connexion). Le choix
   est gardé sur son compte : il la suit d'un appareil à l'autre.
2. Sans choix personnel, c'est **la langue de l'installation** : celle choisie à la première étape
   de l'assistant (*Réglages › Installation*), sinon `PSA_LANGUE` (`fr` par défaut).
3. La langue du navigateur n'est volontairement pas suivie : une équipe voit la même langue tant
   que chacun n'a rien choisi.

Les **documents envoyés aux clients** (devis, factures, mails) suivent la langue de l'installation,
pas celle de la personne qui les prépare.

## Données de départ

Les migrations créent en français les étapes du pipeline, les SLA, les catégories, la règle
« piratage » et les réponses types du support, les modèles de projets et les deux articles du tarif
horaire. Quand l'assistant change la langue de l'installation, `langues/donnees_depart.py` les
passe dans la nouvelle langue, **seulement celles restées intactes** : un nom modifié à la main
n'est jamais touché. Une donnée de départ ajoutée à une migration s'ajoute aussi à ce fichier (un
test vérifie que les deux listes concordent).

## Formats

| Langue | Date courte | Date longue | Heure | Montant | Semaine |
| --- | --- | --- | --- | --- | --- |
| `fr` | 04/12/2026 | 4 décembre 2026 | 14:30 | 12 345,60 € | lundi |
| `en-gb` | 04/12/2026 | 4 December 2026 | 14:30 | €12,345.60 | Monday |
| `en-us` | 12/04/2026 | December 4, 2026 | 2:30 PM | €12,345.60 | Sunday |

Les formats sont dans `langues/formats/<locale>/formats.py`, la place du symbole monétaire dans
`langues/catalogue.py` (`motif_montant`).

## Devise principale

La devise des prix de vente, devis, factures et tableaux de bord est un réglage de l'installation,
indépendant de la langue : la langue décide de l'écriture, la devise du symbole.

| Devise | `fr` | `en-gb` / `en-us` |
| --- | --- | --- |
| `EUR` | 12 345,60 € | €12,345.60 |
| `USD` | 12 345,60 $ | $12,345.60 |
| `GBP` | 12 345,60 £ | £12,345.60 |
| `CHF` | 12 345,60 CHF | CHF 12,345.60 |
| `CAD` | 12 345,60 CA$ | CA$12,345.60 |

1. **Assistant d'installation**, étape *Société* (on y revient par *Réglages › Installation*).
2. Sinon `PSA_DEVISE` (environnement).
3. Sinon l'euro.

Changer de devise ne convertit pas les montants déjà saisis : c'est un réglage d'affichage, à
choisir au lancement. Les achats en devises (commandes fournisseur, distributeurs) gardent leur
propre devise et s'affichent avec le filtre `en_devise` ; Pennylane, comptabilité française,
reste en euros.

Dans le code : filtre `euros` (le nom est historique : il suit la devise principale), `en_devise`
pour un montant dans une autre devise (`{{ prix|en_devise:offre.devise }}`), et en Python
`langues.nombres.montant()` et `langues.devises.devise_principale()`. Ajouter une devise : une
ligne dans `langues/devises.py`, puis la traduction de son nom.

## Organisation des traductions

- Les textes du code sont écrits **en français** : c'est la langue source, sans catalogue.
- `locale/en/` porte l'anglais (orthographe américaine). `en-us` l'utilise tel quel.
- `locale/en_GB/` ne contient que ce qui diffère en anglais britannique (*catalogue*, *colour*,
  *licence*…). Le reste vient de `locale/en/`.
- Les fichiers `.mo` compilés sont versionnés : l'image et l'installation sans conteneur n'ont
  pas besoin de gettext.

Dans le code : `{% translate %}` / `{% blocktranslate %}` dans les gabarits, `gettext` (ou
`gettext_lazy` au niveau d'un module, d'un modèle ou d'un formulaire) en Python. Pour un pluriel,
`{% blocktranslate count n=… %}` ou `ngettext`, jamais le filtre `pluriel` (règle française).
Montants : filtre `euros` ; dates : `|date:"SHORT_DATE_FORMAT"` ou `|date:_("j M Y")` (le format
lui-même se traduit).

## Après avoir ajouté ou modifié un texte

```sh
python manage.py makemessages -l en -l en_GB --no-obsolete --no-location -i "staticfiles/*" -i "docs/*"
# traduire les msgstr vides de locale/en/LC_MESSAGES/django.po (et en_GB si l'orthographe diffère)
python manage.py compilemessages
python manage.py test langues
```

La CI refuse un texte sans traduction anglaise ou un `.mo` pas recompilé.

Une phrase se traduit **en entier** : pas de morceaux recollés autour d'un lien, d'un nom ou d'un
`<b>` (l'ordre des mots change d'une langue à l'autre). Mettre la balise dans la phrase :
`{% blocktranslate %}Écrivez à <b>{{ email }}</b>.{% endblocktranslate %}`, et pour un lien,
`{% url 'x' as url_x %}` avant le bloc.

Les textes envoyés à un autre logiciel ou rangés comme données ne se traduisent pas : requêtes et
filtres d'API, noms d'éléments 1Password, suffixes de groupes Authentik, synonymes de
l'importation, données de départ (étapes, catégories, modèles).

## Textes des scripts

Les scripts (`static/zapram/crm.js`, `documentation.js`) ne passent pas par gettext. Leurs textes
sont déclarés dans `textes_js` (`langues/context_processors.py`), traduits côté serveur et posés
dans la page par `{{ textes_js|json_script:"psa-textes" }}`. Le script les lit avec
`psaTexte("Texte français", {nom: valeur})`, qui remplace `%(nom)s` ; un texte absent reste en
français. Dans un attribut `onclick` d'un gabarit :
`{% filter escapejs %}{% translate "Copié" %}{% endfilter %}`.

## Noms des champs

Un champ sans `verbose_name` traduisible (nom tiré du nom du champ, ou chaîne simple) est traduit
au démarrage par `langues/libelles.py`, sans migration. La liste des textes, pour makemessages,
est générée dans `langues/libelles_modeles.py` ; le test `NomsDesModelesTests` signale un nouveau
champ à y ajouter :

```sh
python manage.py shell -c "from langues.libelles import ecrire_liste; ecrire_liste('langues/libelles_modeles.py')"
```

Pour un nouveau champ, préférer `gettext_lazy("…")` directement dans le modèle.

## Ajouter une langue (exemple : espagnol)

1. `langues/catalogue.py` : ajouter `Langue("es", "Español", "🇪🇸")` à `LANGUES`.
2. `langues/formats/es/formats.py` : formats de date et de nombre (partir de ceux de Django,
   `django/conf/locale/es/formats.py`).
3. `python manage.py makemessages -l es …`, traduire `locale/es/LC_MESSAGES/django.po`,
   `compilemessages`.
4. Ajouter `es` aux boucles des tests de `langues/tests/test_langues.py` et de la CI.

Rien d'autre : le sélecteur, l'assistant d'installation et `PSA_LANGUE` lisent `LANGUES`.

## Glossaire anglais

Les mêmes mots partout, dans l'interface comme dans les documents envoyés aux clients. Le
catalogue `en` est en anglais américain ; `en_GB` n'en change que l'orthographe et quelques mots
(*Postcode*, *Town*, *Cancelled*, *Catalogue*…).

| Français | Anglais | Remarque |
| --- | --- | --- |
| Piste | Lead | demande entrante, pas encore qualifiée |
| Affaire | Deal | opportunité dans le pipeline |
| Devis | Quote | |
| Proposition commerciale | Commercial proposal | document explicatif joint au devis |
| Relance | Follow-up | |
| Bon de commande | Sales order | créé à la signature du devis |
| Commande fournisseur | Supplier order | |
| Facture d'acompte / de solde | Deposit invoice / Final invoice | |
| Mensualité | Monthly invoice (instalment) | |
| Avoir | Credit note | |
| Échéancier | Billing schedule | |
| Facture d'interventions | Service invoice | temps et déplacements du mois |
| Régie | Time and materials | |
| Forfait d'heures | Block of hours | |
| HT / TTC | excl. VAT / incl. VAT | la TVA reste la TVA, même en anglais américain |
| Fiche | Record | |
| Déplacement | Travel | |
| Chrono | Timer | |
| Réglages | Settings | |
| Portail : couper l'accès | Revoke access | |
| Client | Client | jamais *customer* |
| Parc | Devices (*fleet* dans une phrase) | |
| Périmètre (contrat MSP) | Scope | |
| Hors contrat (appareil) | Excluded from contracts | |
| Prise en main à distance | Remote control | |
| Poste (prise en main) | Computer | |
| Niveau 1 / 2 | Tier 1 / 2 | |
| Escalader | Escalate | |
| Problème / contournement / erreur connue | Problem / workaround / known error | vocabulaire ITIL |
| Intervenant (ticket) | Collaborator | |
| Réponse type | Canned reply | |
| Visio | Video call | |
| Coffre (1Password) | Vault | |

Style : phrases courtes, impératif pour les actions (*Save*, *Send to the client*), guillemets
typographiques “ ”, pas d'espace avant « : ? ! % ». Les noms propres (Pennylane, Nextcloud,
Docuseal) et les codes (SIREN, D-U-N-S) ne se traduisent pas.
