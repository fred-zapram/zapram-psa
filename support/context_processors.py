from django.db.models import Q
from django.utils import timezone


def navigation(request):
    """Compteurs du menu Support (écrans de l'équipe seulement)."""
    user = getattr(request, "user", None)
    if getattr(request, "portail", False) or not (user and user.is_authenticated and user.is_staff):
        return {}
    if request.path.startswith(("/admin/", "/oidc/", "/sante/")):
        return {}
    if "support" not in getattr(request, "modules", ()):
        return {}
    from .models import Probleme, Ticket
    maintenant = timezone.now()
    actifs = Ticket.objects.exclude(statut__in=Ticket.STATUTS_TERMINES).exclude(statut__in=Ticket.STATUTS_EN_PAUSE)
    return {"nav_tickets": actifs.count(),
            "nav_problemes": Probleme.objects.exclude(statut=Probleme.Statut.RESOLU).count(),
            "nav_tickets_retard": actifs.filter(Q(resolution_due__lt=maintenant) | Q(
                premiere_reponse_le__isnull=True, premiere_reponse_due__lt=maintenant)).exists()}
