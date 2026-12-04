# Langues de Zapram PSA

Zapram PSA parle français, anglais britannique (`en-gb`) et anglais américain (`en-us`).

## Qui choisit la langue

1. **Chaque personne** choisit la sienne en bas du menu (ou sur la page de connexion). Le choix
   est gardé sur son compte : il la suit d'un appareil à l'autre.
2. Sans choix personnel, c'est **la langue de l'installation** : `PSA_LANGUE` (`fr` par défaut).
3. La langue du navigateur n'est volontairement pas suivie : une équipe voit la même langue tant
   que chacun n'a rien choisi.

Les **documents envoyés aux clients** (devis, factures, mails) suivent la langue de l'installation,
pas celle de la personne qui les prépare.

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

## Ajouter une langue (exemple : espagnol)

1. `langues/catalogue.py` : ajouter `Langue("es", "Español", "🇪🇸")` à `LANGUES`.
2. `langues/formats/es/formats.py` : formats de date et de nombre (partir de ceux de Django,
   `django/conf/locale/es/formats.py`).
3. `python manage.py makemessages -l es …`, traduire `locale/es/LC_MESSAGES/django.po`,
   `compilemessages`.
4. Ajouter `es` aux boucles des tests de `langues/tests/test_langues.py` et de la CI.

Rien d'autre : le sélecteur, l'assistant d'installation et `PSA_LANGUE` lisent `LANGUES`.
