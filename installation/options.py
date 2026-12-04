"""Options activées : variable PSA_OPTIONS et choix de l'assistant d'installation.

Une option est active si elle est déclarée dans PSA_OPTIONS (imposée par l'exploitant, non
modifiable à l'écran) OU cochée dans l'assistant (rangée en base). Le code teste :

    from installation.options import option_active
    if option_active("contrats_recurrents"): ...

`"code" in settings.PSA_OPTIONS` reste valable mais ne voit que l'environnement.

C'est la seule fonction à employer : les modules optionnels (contrats récurrents, contrôle par le
parc, achats et stock, finance Pennylane, reprise Dolibarr) l'appellent tous, si bien qu'une
option cochée dans l'assistant compte autant qu'une option de PSA_OPTIONS.

Pendant une requête, les choix de l'assistant sont lus une seule fois (le menu et le contrôle des
droits interrogent plusieurs options à chaque page). Hors requête (commandes, tâches planifiées,
tests), ils sont relus à chaque appel.
"""
import os
import threading

from django.conf import settings
from django.db import DatabaseError

from .catalogue import OPTIONS_PAR_CODE

_requete = threading.local()


def options_environnement():
    """Options imposées par l'environnement (PSA_OPTIONS)."""
    valeur = getattr(settings, "PSA_OPTIONS", None)
    if valeur is None:
        valeur = [v.strip() for v in os.environ.get("PSA_OPTIONS", "").split(",") if v.strip()]
    return frozenset(v.strip().lower() for v in valeur if v.strip())


def _lire_choix():
    from .models import Installation
    try:
        i = Installation.courante()
    except DatabaseError:  # base pas encore migrée
        return frozenset()
    return frozenset(i.options) if i else frozenset()


def options_choisies():
    """Options cochées dans l'assistant."""
    if not getattr(_requete, "active", False):
        return _lire_choix()
    if getattr(_requete, "choix", None) is None:
        _requete.choix = _lire_choix()
    return _requete.choix


def debut_requete(**kwargs):
    _requete.active, _requete.choix = True, None


def fin_requete(**kwargs):
    _requete.active, _requete.choix = False, None


def oublier_choix(**kwargs):
    """Après un passage dans l'assistant : relire les choix au prochain appel."""
    _requete.choix = None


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
