"""Thème visuel de l'installation : couleurs, logos et icône de la société qui exploite le PSA.

Un thème est un dossier `themes/<nom>/` parmi les fichiers statiques, avec un `theme.json` :

    {"nom": "Exemple", "sigle": "EXEMPLE",
     "couleurs": {"principale": "#…", "nuit": "#…", "ciel": "#…", "pale": "#…",
                  "accent_sombre": "#…", "accent_fond_sombre": "#…"},
     "logo": "logo.svg", "logo_blanc": "logo-blanc.svg", "symbole_blanc": "symbole-blanc.svg",
     "icone": "icone.png", "symbole_anime": "symbole-anime.svg", "logo_blanc_anime": "logo-blanc-anime.svg"}

`symbole_anime` et `logo_blanc_anime` (facultatifs) sont des SVG insérés tels quels dans la page, à
la place du symbole de la barre latérale et du logo blanc (connexion, portail) : leur racine porte
la classe `logo-anime`, et la classe `logo-joue` posée par static/zapram/logo-anime.js joue
l'animation au chargement de la page puis une fois par geste de défilement. Ils viennent de
l'exploitant, comme le reste du thème.

Les fichiers absents sont remplacés par le nom de la société (PSA_SOCIETE_NOM). Thèmes livrés :
`neutre` (par défaut) et `zapram`. Un thème maison s'ajoute dans un dossier déclaré par
PSA_THEMES_DOSSIER (rangé sous `themes/` avant `collectstatic`), puis PSA_THEME=<nom>.
"""
import json
import re
from functools import lru_cache
from pathlib import Path

from django.conf import settings
from django.contrib.staticfiles import finders
from django.templatetags.static import static
from django.utils.safestring import mark_safe

COULEURS_NEUTRES = {"principale": "#157175", "nuit": "#0C3031", "ciel": "#85CED1", "pale": "#E1F3F4",
                    "accent_sombre": "#85CED1", "accent_fond_sombre": "#123436"}
FICHIERS = ("logo", "logo_blanc", "symbole_blanc", "icone")
ANIMES = ("symbole_anime", "logo_blanc_anime")


@lru_cache(maxsize=None)
def _lire(nom):
    """Description du thème `nom` : couleurs complètes et chemin local de chaque fichier présent."""
    chemin = finders.find(f"themes/{nom}/theme.json")
    if not chemin:
        if nom != "neutre":
            return _lire("neutre")
        return {"code": "neutre", "nom": "Neutre", "sigle": "", "couleurs": dict(COULEURS_NEUTRES),
                "fichiers": {}, "en_ligne": {}}
    donnees = json.loads(Path(chemin).read_text(encoding="utf-8"))
    fichiers = {}
    for cle in FICHIERS:
        nom_fichier = donnees.get(cle)
        if nom_fichier and finders.find(f"themes/{nom}/{nom_fichier}"):
            fichiers[cle] = f"themes/{nom}/{nom_fichier}"
    en_ligne = {}
    for cle in ANIMES:
        nom_fichier = donnees.get(cle)
        chemin_svg = nom_fichier and finders.find(f"themes/{nom}/{nom_fichier}")
        if chemin_svg:
            en_ligne[cle] = _svg_en_ligne(Path(chemin_svg).read_text(encoding="utf-8"))
    return {"code": nom, "nom": donnees.get("nom", nom), "sigle": donnees.get("sigle", ""),
            "couleurs": {**COULEURS_NEUTRES, **donnees.get("couleurs", {})}, "fichiers": fichiers,
            "en_ligne": en_ligne}


def _svg_en_ligne(texte):
    """Balisage d'un SVG à insérer dans la page : sans prologue, titre ni métadonnées, masqué aux
    lecteurs d'écran (le lien ou le texte voisin porte déjà le nom de la société)."""
    debut = texte.find("<svg")
    if debut < 0:
        return ""
    texte = re.sub(r"<(metadata|title)\b.*?</\1>", "", texte[debut:], flags=re.S)
    tete, reste = texte.split(">", 1)
    tete = re.sub(r'\s(?:role|aria-label|aria-hidden|focusable)="[^"]*"', "", tete)
    return mark_safe(f'{tete} aria-hidden="true" focusable="false">{reste}'.strip())


def theme_actif():
    return _lire(settings.PSA_THEME)


def chemin_local(cle):
    """Chemin sur disque d'un fichier du thème (pour les PDF), ou None s'il n'en a pas."""
    relatif = theme_actif()["fichiers"].get(cle)
    return finders.find(relatif) if relatif else None


def dossier_latex():
    """Dossier `latex/` du thème actif (identité et logo des PDF LaTeX), ou None."""
    chemin = finders.find(f"themes/{theme_actif()['code']}/latex/zapram-identite.tex")
    return Path(chemin).parent if chemin else None


def preambule_latex():
    """Lignes placées avant \\documentclass : nom de la société et couleurs du thème, lus par
    l'identité neutre de la classe (annexes/latex/zapram-identite.tex)."""
    from documentation.rendu import tex_echappe

    c = theme_actif()["couleurs"]
    return [f"\\def\\psasocietenom{{{tex_echappe(settings.PSA_SOCIETE_NOM)}}}"] + [
        f"\\def\\psacouleur{nom}{{{c[cle].lstrip('#').upper()}}}"
        for nom, cle in (("principale", "principale"), ("nuit", "nuit"), ("pale", "pale"))]


def contexte(request):
    """Variables `theme`, `societe` et `source_url` des gabarits."""
    t = theme_actif()
    urls = {cle: static(relatif) for cle, relatif in t["fichiers"].items()}
    return {
        "societe": settings.PSA_SOCIETE_NOM,
        "portail_pied": settings.PSA_PORTAIL_PIED,
        "source_url": settings.PSA_SOURCE_URL,
        "groupe_utilisateurs": settings.PSA_GROUPE_UTILISATEURS,
        "theme": {**t, **urls, "sigle": t["sigle"] or settings.PSA_SOCIETE_NOM.upper()},
    }
