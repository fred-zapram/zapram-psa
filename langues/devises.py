"""Devise principale de l'installation : celle des prix de vente, devis, factures et tableaux de bord.

Ordre : le choix fait dans l'assistant d'installation (Réglages › Installation, étape Société), sinon
PSA_DEVISE (environnement), sinon l'euro. Le formatage suit la langue (langues/nombres.py) :
« 12 345,60 $ » en français, « $12,345.60 » en anglais.

Ce n'est pas le multi-devise des achats : une commande fournisseur garde sa devise et son taux de
change ; ce taux la ramène à la devise principale.

Ajouter une devise : une ligne dans DEVISES (code ISO 4217, symbole, nom), puis la traduction du nom.
"""
import time
from dataclasses import dataclass

from django.conf import settings
from django.utils.translation import gettext_lazy as _


@dataclass(frozen=True)
class Devise:
    code: str      # ISO 4217 : "EUR", "USD"…
    symbole: str   # tel qu'écrit à côté du montant
    nom: str


DEVISES = [
    Devise("EUR", "€", _("Euro")),
    Devise("USD", "$", _("Dollar américain")),
    Devise("GBP", "£", _("Livre sterling")),
    Devise("CHF", "CHF", _("Franc suisse")),
    Devise("CAD", "CA$", _("Dollar canadien")),
]
PAR_CODE = {d.code: d for d in DEVISES}
DEVISE_PAR_DEFAUT = "EUR"


def choix():
    """Pour un champ de formulaire : [("EUR", "Euro (€)"), …]."""
    return [(d.code, f"{d.nom} ({d.symbole})") for d in DEVISES]


def symbole(code):
    """« € » pour EUR ; le code lui-même pour une devise que le PSA ne connaît pas (« SEK »)."""
    d = PAR_CODE.get((code or "").upper())
    return d.symbole if d else (code or "")


def devise_environnement():
    code = (getattr(settings, "PSA_DEVISE", "") or "").strip().upper()
    return code if code in PAR_CODE else DEVISE_PAR_DEFAUT


# Le filtre « euros » est appelé des dizaines de fois par page : la devise est relue en base au plus
# une fois par requête (request_started vide ce cache), et au plus toutes les minutes hors requête
# (commandes, tâches planifiées).
_cache = {}
DUREE_CACHE = 60


def vider_cache(**kwargs):
    _cache.clear()


def devise_principale():
    """Code de la devise principale de l'installation."""
    maintenant = time.monotonic()
    if _cache and maintenant - _cache["lu_le"] < DUREE_CACHE:
        return _cache["code"]
    code = _devise_installation() or devise_environnement()
    _cache.update(code=code, lu_le=maintenant)
    return code


def _devise_installation():
    from django.apps import apps
    from django.db import DatabaseError

    if not apps.is_installed("installation"):
        return ""
    from installation.models import Installation
    try:
        code = Installation.objects.filter(pk=1).values_list("devise", flat=True).first()
    except DatabaseError:  # base pas encore migrée
        return ""
    return code if code in PAR_CODE else ""
