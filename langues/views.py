from django.conf import settings
from django.http import HttpResponseRedirect
from django.utils.http import url_has_allowed_host_and_scheme
from django.views.decorators.http import require_POST

from .catalogue import PAR_CODE
from .models import PreferenceLangue
from .services import CLE_SESSION

DUREE_COOKIE = 365 * 24 * 3600


@require_POST
def choisir(request):
    """Change la langue de l'interface : pour la personne connectée (toutes ses sessions), et par
    cookie pour les pages publiques (connexion, portail client)."""
    code = request.POST.get("langue", "").lower()
    suite = request.POST.get("suivant") or request.META.get("HTTP_REFERER") or "/"
    if not url_has_allowed_host_and_scheme(suite, allowed_hosts={request.get_host()},
                                           require_https=request.is_secure()):
        suite = "/"
    reponse = HttpResponseRedirect(suite)
    if code not in PAR_CODE:
        return reponse
    if request.user.is_authenticated:
        PreferenceLangue.objects.update_or_create(user=request.user, defaults={"langue": code})
        request.session[CLE_SESSION] = code
    reponse.set_cookie(settings.LANGUAGE_COOKIE_NAME, code, max_age=DUREE_COOKIE, samesite="Lax",
                       secure=request.is_secure(), httponly=True)
    return reponse
