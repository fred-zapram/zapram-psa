from django.utils import translation
from django.utils.cache import patch_vary_headers

from .services import langue_de


class LangueMiddleware:
    """Remplace django.middleware.locale.LocaleMiddleware : la langue vient de la personne ou de
    l'installation, pas de l'en-tête Accept-Language du navigateur. À placer après
    AuthenticationMiddleware."""

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        code = langue_de(request)
        # La langue n'est active que le temps de la requête : le fil d'exécution retrouve ensuite
        # la sienne (sinon elle déborde sur le travail suivant du même fil, et sur les tests).
        with translation.override(code):
            request.LANGUAGE_CODE = translation.get_language()
            response = self.get_response(request)
        response.headers.setdefault("Content-Language", request.LANGUAGE_CODE)
        patch_vary_headers(response, ("Cookie",))
        return response
