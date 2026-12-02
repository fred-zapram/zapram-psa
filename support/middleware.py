from django.conf import settings
from django.core.exceptions import DisallowedHost
from django.shortcuts import redirect


class PortailMiddleware:
    """Sur l'hôte du portail (SUPPORT_HOTE_PORTAIL), servir le portail client et lui seul (ni admin ni écrans de l'équipe).

    Placé après l'authentification : un compte client qui arrive sur le CRM est renvoyé au portail.
    """

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        try:
            hote = request.get_host().split(":")[0].lower()
        except DisallowedHost:
            hote = ""
        request.portail = bool(hote) and hote == settings.SUPPORT_HOTE_PORTAIL.lower()
        if request.portail:
            request.urlconf = "support.urls_portail"
        elif (request.user.is_authenticated and not request.user.is_staff
              and hasattr(request.user, "acces_portail") and not request.path.startswith("/deconnexion")):
            return redirect(settings.SUPPORT_PORTAIL_URL + "/")
        return self.get_response(request)
