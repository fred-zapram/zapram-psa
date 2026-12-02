from django.db.models import Q


def navigation(request):
    """Pastille de la barre latérale : bons de commande dont le rendez-vous reste à prendre."""
    user = getattr(request, "user", None)
    if not (user and user.is_authenticated and user.is_staff):
        return {}
    if request.path.startswith(("/admin/", "/oidc/", "/sante/")):
        return {}
    if "commandes" not in getattr(request, "modules", ()):
        return {}
    from .models import BonCommande, LigneBonCommande, RendezVous
    n = (BonCommande.objects.exclude(statut__in=[BonCommande.Statut.TERMINE, BonCommande.Statut.ANNULE])
         .filter(lignes__type=LigneBonCommande.Type.INTERVENTION)
         .exclude(Q(rendez_vous__statut=RendezVous.Statut.CONFIRME))
         .distinct().count())
    return {"nav_bc_rdv": n}
