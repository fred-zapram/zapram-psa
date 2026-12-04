"""Quelle langue parler, à qui."""
from django.conf import settings
from django.utils import translation

from .catalogue import PAR_CODE

CLE_SESSION = "langue"


def langue_installation():
    """Langue par défaut de l'installation : PSA_LANGUE (réglage), sinon le français."""
    code = (getattr(settings, "PSA_LANGUE", "") or settings.LANGUAGE_CODE).lower()
    return code if code in PAR_CODE else "fr"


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
