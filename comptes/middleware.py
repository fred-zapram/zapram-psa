from .views import sante


class SanteMiddleware:
    """Répond à /sante/ avant toute autre vérification.

    Les contrôles de santé (Docker, Coolify) appellent http://127.0.0.1:8000/sante/,
    un nom d'hôte que Django refuserait (ALLOWED_HOSTS ne contient que les noms publics).
    Cette réponse ne lit ni l'hôte ni la session, et ne révèle rien.
    """

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        if request.path == "/sante/":
            return sante(request)
        return self.get_response(request)
