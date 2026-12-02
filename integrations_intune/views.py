"""/integrations/intune/ : locataires Microsoft 365 des clients et leur rattachement."""
import re

from django.contrib import messages
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.views.decorators.http import require_POST

from clients.models import Client
from espace.views import ecran, suivant
from integrations.execution import lancer
from integrations.registre import connecteur

from .models import CODE, GENRE, locataires

# GUID du locataire, ou domaine (contoso.onmicrosoft.com, contoso.fr) que Microsoft accepte aussi.
MOTIF_LOCATAIRE = re.compile(r"[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}"
                             r"|[a-z0-9][a-z0-9.-]*\.[a-z]{2,}")


@ecran
def locataires_vue(request):
    c = connecteur(CODE)
    liens = list(locataires().select_related("client").order_by("client__nom"))
    for lien in liens:
        lien.consentement = c.lien_consentement(lien.id_externe) if c.reglage("client_id") else ""
    return render(request, "integrations_intune/locataires.html", {
        "liens": liens, "integration": c.integration,
        "clients": Client.objects.exclude(statut=Client.Statut.ANCIEN).only("pk", "nom", "code_client")})


@ecran
@require_POST
def ajouter(request):
    valeur = (request.POST.get("locataire") or "").strip().lower()
    client = get_object_or_404(Client, pk=request.POST.get("client") or 0)
    if not MOTIF_LOCATAIRE.fullmatch(valeur):
        messages.error(request, "ID de locataire illisible : un GUID (Entra ID › Vue d'ensemble) ou un domaine "
                                "comme client.onmicrosoft.com.")
        return redirect("intune_locataires")
    lien, cree = locataires().get_or_create(integration=CODE, genre=GENRE, id_externe=valeur,
                                            defaults={"client": client, "libelle": client.nom[:255],
                                                      "vu_le": timezone.now()})
    if not cree and lien.client_id != client.pk:
        messages.error(request, f"Ce locataire est déjà rattaché à {lien.client or 'un autre client'}.")
    else:
        messages.success(request, f"Locataire ajouté pour {client}. Faites approuver l'application par son "
                                  "administrateur, puis synchronisez.")
    return redirect("intune_locataires")


@ecran
@require_POST
def retirer(request, pk):
    lien = get_object_or_404(locataires(), pk=pk)
    lien.delete()
    messages.info(request, "Locataire retiré, avec ses appareils.")
    return redirect(suivant(request, "intune_locataires"))


@ecran
@require_POST
def actualiser(request):
    journal = lancer(connecteur(CODE), "appareils", par=request.user)
    (messages.error if journal.statut == "erreur" else messages.success)(
        request, f"Appareils Intune : {journal.message}")
    return redirect(suivant(request, "intune_locataires"))
