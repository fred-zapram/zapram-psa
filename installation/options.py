"""Options activées : variable PSA_OPTIONS et choix de l'assistant d'installation.

Une option est active si elle est déclarée dans PSA_OPTIONS (imposée par l'exploitant, non
modifiable à l'écran) OU cochée dans l'assistant (rangée en base). Le code teste :

    from installation.options import option_active
    if option_active("contrats_recurrents"): ...

`"code" in settings.PSA_OPTIONS` reste valable mais ne voit que l'environnement.
"""
import os

from django.conf import settings
from django.db import DatabaseError

from .catalogue import OPTIONS_PAR_CODE


def options_environnement():
    """Options imposées par l'environnement (PSA_OPTIONS)."""
    valeur = getattr(settings, "PSA_OPTIONS", None)
    if valeur is None:
        valeur = [v.strip() for v in os.environ.get("PSA_OPTIONS", "").split(",") if v.strip()]
    return frozenset(valeur)


def options_choisies():
    """Options cochées dans l'assistant."""
    from .models import Installation
    try:
        i = Installation.courante()
    except DatabaseError:  # base pas encore migrée
        return frozenset()
    return frozenset(i.options) if i else frozenset()


def options_actives():
    return options_environnement() | options_choisies()


def option_active(code):
    return code in options_actives()


def completer(codes):
    """Ajoute les options requises par celles demandées (controle_parc => contrats_recurrents)."""
    codes = set(codes)
    for code in list(codes):
        option = OPTIONS_PAR_CODE.get(code)
        if option:
            codes.update(option.requiert)
    return codes
