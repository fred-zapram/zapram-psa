from django.http import Http404
from django.shortcuts import render
from django.utils.functional import SimpleLazyObject

from .modules import ADRESSES_ADMIN, PAR_CODE, module_de, modules_de, option_active


class ModulesMiddleware:
    """Calcule les modules ouverts au compte et refuse les adresses des autres.

    Placé après PortailMiddleware : le portail client (SUPPORT_HOTE_PORTAIL) a ses propres règles.
    Les comptes non connectés passent : chaque vue renvoie déjà vers la connexion.
    """

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        user = request.user
        request.modules = SimpleLazyObject(lambda: modules_de(user))
        if getattr(request, "portail", False) or not (user.is_authenticated and user.is_staff):
            return self.get_response(request)
        chemin = request.path
        if chemin.startswith(ADRESSES_ADMIN) and not user.is_superuser:
            return render(request, "droits/refus.html", {"module": None}, status=403)
        code = module_de(chemin)
        if code and PAR_CODE[code].option and not option_active(PAR_CODE[code].option):
            raise Http404("Option non activée sur cette installation.")
        if code and code not in request.modules:
            return render(request, "droits/refus.html", {"module": PAR_CODE[code]}, status=403)
        return self.get_response(request)
