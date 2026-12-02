"""Le chrono se met en pause quand on quitte sa fiche (pour ouvrir un autre ticket, par exemple).

Avant la vue : une page ouverte en dehors de la fiche du chrono en marche (et de ses sous-pages, comme
« Modifier ») met ce chrono en pause. Après la vue : si la réponse n'est pas une page affichée (fichier
téléchargé, PDF, redirection d'un formulaire), la pause est défaite, sans perdre une seconde.
Les appels du chrono lui-même, les appels en arrière-plan et le portail client ne comptent pas."""
from django.utils import timezone

IGNORES = ("/chrono/", "/static/", "/media/", "/admin/", "/oidc/", "/sante/", "/favicon")


class PauseEnQuittantMiddleware:
    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        pause = self._mettre_en_pause(request)
        response = self.get_response(request)
        if pause is not None:
            page = response.status_code == 200 and response.get("Content-Type", "").startswith("text/html")
            if not page:
                chrono, reprise_le, cumul_s = pause
                type(chrono).objects.filter(pk=chrono.pk, reprise_le__isnull=True).update(
                    reprise_le=reprise_le, cumul_s=cumul_s)
        return response

    def _mettre_en_pause(self, request):
        if request.method != "GET" or request.path.startswith(IGNORES):
            return None
        if request.headers.get("X-Requested-With") or request.headers.get("Sec-Fetch-Dest") not in (None, "document"):
            return None
        user = getattr(request, "user", None)
        if getattr(request, "portail", False) or not (user and user.is_authenticated and user.is_staff):
            return None
        from . import cibles
        from .models import Chrono
        chrono = Chrono.objects.filter(utilisateur=user, reprise_le__isnull=False).select_related(
            "content_type").first()
        if chrono is None:
            return None
        cible, objet = cibles.pour_type(chrono.content_type), chrono.cible
        if cible is None or objet is None or request.path.startswith(cible.url(objet)):
            return None
        avant = (chrono, chrono.reprise_le, chrono.cumul_s)
        chrono.cumul_s = chrono.secondes(timezone.now())
        chrono.reprise_le = None
        chrono.save(update_fields=["cumul_s", "reprise_le"])
        return avant
