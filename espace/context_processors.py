from django.utils import timezone


def navigation(request):
    """Pastilles de la barre latérale : relances dues et pistes à trier."""
    user = getattr(request, "user", None)
    if not (user and user.is_authenticated and user.is_staff):
        return {}
    if request.path.startswith(("/admin/", "/oidc/", "/sante/")):
        return {}
    if "commercial" not in getattr(request, "modules", ()):
        return {}
    from commercial.models import Activite, Piste
    from facturation.models import Facture
    return {
        "nav_factures": Facture.objects.filter(
            statut__in=(Facture.Statut.A_EMETTRE, Facture.Statut.ERREUR)).count(),
        "nav_relances": Activite.objects.filter(fait=False, echeance__lte=timezone.localdate()).count(),
        "nav_pistes": Piste.objects.filter(statut=Piste.Statut.NOUVELLE).count(),
    }
