"""Quelle langue parler, à qui."""
import time

from django.conf import settings
from django.utils import translation

from .catalogue import PAR_CODE

CLE_SESSION = "langue"


def langue_environnement():
    """Langue déclarée sur le serveur : PSA_LANGUE, sinon le français."""
    code = (getattr(settings, "PSA_LANGUE", "") or settings.LANGUAGE_CODE).lower()
    return code if code in PAR_CODE else "fr"


# Lue à chaque page pour qui n'a pas choisi de langue : relue en base au plus une fois par requête
# (request_started vide ce cache, comme celui de la devise), et au plus toutes les minutes hors requête.
_cache = {}
DUREE_CACHE = 60


def vider_cache(**kwargs):
    _cache.clear()


def langue_installation():
    """Langue par défaut de l'installation : celle choisie dans l'assistant d'installation, sinon
    PSA_LANGUE, sinon le français."""
    maintenant = time.monotonic()
    if _cache and maintenant - _cache["lu_le"] < DUREE_CACHE:
        return _cache["code"]
    code = _langue_assistant() or langue_environnement()
    _cache.update(code=code, lu_le=maintenant)
    return code


def _langue_assistant():
    from django.apps import apps
    from django.db import DatabaseError

    if not apps.is_installed("installation"):
        return ""
    from installation.models import Installation
    try:
        code = Installation.objects.filter(pk=1).values_list("langue", flat=True).first()
    except DatabaseError:  # base pas encore migrée
        return ""
    return code if code in PAR_CODE else ""


def langue_documents():
    """Langue des documents envoyés aux clients (devis, factures, mails) : celle de l'installation,
    quelle que soit la langue d'interface de la personne qui les prépare."""
    return langue_installation()


def langue_preferee(user):
    """Langue choisie par la personne, ou "" si elle n'en a pas choisi."""
    if not getattr(user, "is_authenticated", False):
        return ""
    from .models import PreferenceLangue
    pref = PreferenceLangue.objects.filter(user=user).values_list("langue", flat=True).first()
    return pref if pref in PAR_CODE else ""


def langue_de(request):
    """Ordre : choix de la personne connectée (gardé en session), puis cookie (pages publiques :
    connexion, portail), puis langue de l'installation. La langue du navigateur n'est pas suivie :
    une équipe partage la même langue tant que chacun n'a rien choisi."""
    user = getattr(request, "user", None)
    session = getattr(request, "session", None)
    if user is not None and user.is_authenticated and session is not None:
        if CLE_SESSION not in session:
            session[CLE_SESSION] = langue_preferee(user)
        if session[CLE_SESSION] in PAR_CODE:
            return session[CLE_SESSION]
    cookie = request.COOKIES.get(settings.LANGUAGE_COOKIE_NAME, "").lower()
    if cookie in PAR_CODE:
        return cookie
    return langue_installation()


def activer(code):
    translation.activate(code)
    return translation.get_language()


def en_langue_documents(fonction):
    """Décorateur : la fonction produit un document pour un client (devis, facture, mail,
    rendez-vous) ; elle parle la langue des documents, pas celle de la personne connectée."""
    from functools import wraps

    @wraps(fonction)
    def enveloppe(*args, **kwargs):
        with translation.override(langue_documents()):
            return fonction(*args, **kwargs)
    return enveloppe
