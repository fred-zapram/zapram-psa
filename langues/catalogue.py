"""Langues proposées par Zapram PSA.

Ce module ne dépend pas de Django : config/settings.py le lit pour construire LANGUAGES.
Ajouter une langue (espagnol, italien…) : voir docs/langues.md.
"""
from dataclasses import dataclass


@dataclass(frozen=True)
class Langue:
    code: str      # code Django, en minuscules : "fr", "en-gb", "en-us"
    nom: str       # nom de la langue dans cette langue, tel qu'affiché dans le sélecteur
    drapeau: str   # repère visuel du sélecteur
    # Place du symbole monétaire : {n} le nombre, {s} le symbole (les séparateurs viennent des formats).
    motif_montant: str = "{n} {s}"


LANGUES = [
    Langue("fr", "Français", "🇫🇷"),
    Langue("en-gb", "English (UK)", "🇬🇧", motif_montant="{s}{n}"),
    Langue("en-us", "English (US)", "🇺🇸", motif_montant="{s}{n}"),
]
PAR_CODE = {x.code: x for x in LANGUES}
# Langue d'origine des textes du code : elle n'a pas de catalogue de traduction.
LANGUE_SOURCE = "fr"


def langue(code):
    """La langue du code, ou celle de sa famille (« en » → « en-gb »), ou le français."""
    code = (code or "").lower().replace("_", "-")
    if code in PAR_CODE:
        return PAR_CODE[code]
    famille = code.split("-")[0]
    return next((x for x in LANGUES if x.code.split("-")[0] == famille), PAR_CODE[LANGUE_SOURCE])
