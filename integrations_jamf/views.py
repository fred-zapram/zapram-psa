"""/integrations/jamf/ : sites Jamf Pro et leur rattachement aux clients."""
from django.contrib import messages
from django.db.models import Count
from django.shortcuts import get_object_or_404, redirect, render
from django.views.decorators.http import require_POST

from clients.models import Client
from espace.views import ecran, suivant
from integrations.execution import lancer
from integrations.registre import connecteur

from .models import CODE, sites
from django.utils.translation import gettext as _


@ecran
def sites_vue(request):
    return render(request, "integrations_jamf/sites.html", {
        "liens": sites().select_related("client").annotate(nb=Count("appareils_jamf")).order_by("libelle"),
        "integration": connecteur(CODE).integration,
        "clients": Client.objects.exclude(statut=Client.Statut.ANCIEN).only("pk", "nom", "code_client")})


@ecran
@require_POST
def rattacher(request, pk):
    lien = get_object_or_404(sites(), pk=pk)
    valeur = request.POST.get("client") or ""
    lien.client = get_object_or_404(Client, pk=valeur) if valeur else None
    lien.donnees = {**(lien.donnees or {}), "manuel": True}
    lien.save(update_fields=["client", "donnees", "modifie_le"])
    if lien.client:
        messages.success(request, _("Site « %(libelle)s » rattaché à %(client)s.") % {"libelle": lien.libelle, "client": lien.client})
    else:
        messages.success(request, _("Site « %(libelle)s » détaché de son client.") % {"libelle": lien.libelle})
    return redirect(suivant(request, "jamf_sites"))


@ecran
@require_POST
def actualiser(request):
    journal = lancer(connecteur(CODE), "appareils", par=request.user)
    (messages.error if journal.statut == "erreur" else messages.success)(request, (_("Jamf Pro : %(message)s") % {"message": journal.message}))
    return redirect(suivant(request, "jamf_sites"))
