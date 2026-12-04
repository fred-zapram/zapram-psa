from django.db import connection
from django.http import JsonResponse
from django.utils.translation import gettext as _


def sante(request):
    """Contrôle de santé : l'application répond et la base aussi."""
    try:
        with connection.cursor() as c:
            c.execute("SELECT 1")
        return JsonResponse({"etat": "ok"})
    except Exception:  # noqa: BLE001
        return JsonResponse({"etat": _("base injoignable")}, status=503)
