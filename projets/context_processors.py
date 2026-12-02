from django.utils import timezone


def navigation(request):
    """Pastille de la barre latérale : tâches ouvertes assignées à soi, dans les projets en cours."""
    user = getattr(request, "user", None)
    if not (user and user.is_authenticated and user.is_staff):
        return {}
    if request.path.startswith(("/admin/", "/oidc/", "/sante/")):
        return {}
    if "projet" not in getattr(request, "modules", ()):
        return {}
    from .models import Projet, Tache
    taches = (Tache.objects.filter(assigne=user, projet__statut__in=[
        Projet.Statut.A_DEMARRER, Projet.Statut.EN_COURS, Projet.Statut.EN_PAUSE])
        .exclude(statut__in=[Tache.Statut.FAITE, Tache.Statut.ANNULEE]))
    return {"nav_mes_taches": taches.count(),
            "nav_mes_taches_retard": taches.filter(echeance__lt=timezone.localdate()).exists()}
