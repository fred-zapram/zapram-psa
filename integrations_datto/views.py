"""Écrans Datto RMM : rattachement des sites aux clients, alertes en cours."""
from django.contrib import messages
from django.db.models import BooleanField, Count, ExpressionWrapper, Q
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.views.decorators.http import require_POST

from clients.models import Client
from espace.views import ecran

from .models import AlerteDatto, sites
from django.utils.translation import gettext as _


@ecran
def sites_vue(request):
    vue = request.GET.get("vue", "")
    tous = sites().annotate(nb=Count("appareils_datto", distinct=True),
                            alertes=Count("alertes_datto", filter=Q(alertes_datto__resolue_le__isnull=True),
                                          distinct=True))
    filtres = {"": Q(), "a_rattacher": Q(client__isnull=True), "rattaches": Q(client__isnull=False)}
    noms = {"": _("Tous"), "a_rattacher": _("À rattacher"), "rattaches": _("Rattachés")}
    onglets = [(k, noms[k], tous.filter(f).count()) for k, f in filtres.items()]
    liste = tous.filter(filtres.get(vue, Q())).select_related("client").annotate(
        sans_client=ExpressionWrapper(Q(client__isnull=True), output_field=BooleanField())).order_by("-sans_client", "libelle")
    clients = Client.objects.exclude(statut=Client.Statut.SUSPECT).only("pk", "nom", "code_client").order_by("nom")
    return render(request, "integrations_datto/sites.html",
                  {"sites": liste, "clients": clients, "onglets": onglets, "vue": vue})


@ecran
@require_POST
def rattacher(request, pk):
    lien = get_object_or_404(sites(), pk=pk)
    valeur = request.POST.get("client") or ""
    lien.client = get_object_or_404(Client, pk=valeur) if valeur else None
    # Choix fait à la main : le rattachement par code client ne le remplace plus.
    lien.donnees = {**(lien.donnees or {}), "manuel": True}
    lien.save(update_fields=["client", "donnees", "modifie_le"])
    if lien.client:
        messages.success(request, (_("Site « %(libelle)s » rattaché à %(nom)s. Ses alertes ouvriront des tickets à la prochaine synchronisation.") % {"libelle": lien.libelle, "nom": lien.client.nom}))
    else:
        messages.success(request, (_("Site « %(libelle)s » détaché.") % {"libelle": lien.libelle}))
    vue = request.POST.get("vue") or ""
    return redirect(reverse("datto_sites") + (f"?vue={vue}" if vue in ("a_rattacher", "rattaches") else ""))


@ecran
def alertes_vue(request):
    vue = request.GET.get("vue", "ouvertes")
    base = AlerteDatto.objects.select_related("site__client", "appareil", "ticket")
    filtres = {"ouvertes": Q(resolue_le__isnull=True), "sans_ticket": Q(resolue_le__isnull=True, ticket__isnull=True),
               "resolues": Q(resolue_le__isnull=False)}
    noms = {"ouvertes": _("Ouvertes"), "sans_ticket": _("Sans ticket"), "resolues": _("Résolues")}
    onglets = [(k, noms[k], base.filter(f).count()) for k, f in filtres.items()]
    alertes = base.filter(filtres.get(vue, filtres["ouvertes"]))
    if vue == "resolues":
        alertes = alertes.order_by("-resolue_le")
    return render(request, "integrations_datto/alertes.html",
                  {"alertes": alertes[:200], "onglets": onglets, "vue": vue})
