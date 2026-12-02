from django.http import Http404
from django.shortcuts import render

from droits.modules import PAR_CODE

from .registre import classe

PREFIXE = "/integrations/"


class IntegrationsMiddleware:
    """Écrans propres à un connecteur (/integrations/<code>/…) : connecteur activé, et module ouvert au compte.

    Placé après droits.middleware.ModulesMiddleware (qui calcule request.modules).
    """

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        return self.get_response(request)

    def process_view(self, request, vue, args, kwargs):
        if not request.path.startswith(PREFIXE) or getattr(request, "portail", False):
            return None
        user = request.user
        if not (user.is_authenticated and user.is_staff):
            return None  # chaque vue renvoie vers la connexion
        code = request.path[len(PREFIXE):].split("/", 1)[0]
        c = classe(code)
        if c is None:
            return None
        from .registre import est_actif
        if not est_actif(code) and not user.is_superuser:
            raise Http404("Intégration désactivée")
        if user.is_superuser or c.module is None or c.module in request.modules:
            return None
        return render(request, "droits/refus.html", {"module": PAR_CODE.get(c.module)}, status=403)
