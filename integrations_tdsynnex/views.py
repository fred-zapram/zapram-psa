"""Écrans TD SYNNEX (/integrations/tdsynnex/…), ouverts au module Produits/Services.

Le middleware du socle renvoie 404 si le connecteur est désactivé et 403 si le module est fermé au compte.
"""
from django.contrib import messages
from django.core.paginator import Paginator
from django.db.models import Q
from django.shortcuts import get_object_or_404, redirect, render
from django.views.decorators.http import require_POST

from clients.models import Client
from espace.views import ecran
from integrations.base import ErreurConnecteur
from integrations.models import LienExterne
from integrations.registre import connecteur

from .models import CommandeTDSynnex
from django.utils.translation import gettext as _


def _td():
    return connecteur("tdsynnex")


@ecran
def catalogue(request):
    q = request.GET.get("q", "").strip()
    try:
        page = max(1, int(request.GET.get("page", 1)))
    except ValueError:
        page = 1
    produits, pagination, erreur = [], {}, ""
    if q or request.GET.get("tout"):
        try:
            produits, pagination = _td().rechercher(q, page=page)
        except ErreurConnecteur as e:
            erreur = str(e)
    total_pages = int(pagination.get("totalPages") or 1)
    return render(request, "integrations_tdsynnex/catalogue.html", {
        "q": q, "produits": produits, "erreur": erreur, "recherche": bool(q or request.GET.get("tout")),
        "page": page, "total_pages": total_pages, "total": pagination.get("totalRecords"),
        "precedente": page - 1 if page > 1 else None, "suivante": page + 1 if page < total_pages else None,
        "coefficient": _td().coefficient(), "tout": request.GET.get("tout", ""),
    })


@ecran
def commandes(request):
    statut = request.GET.get("statut", "")
    q = request.GET.get("q", "").strip()
    liste = CommandeTDSynnex.objects.select_related("client")
    if statut:
        liste = liste.filter(statut=statut)
    if q:
        liste = liste.filter(Q(id_externe__icontains=q) | Q(client__nom__icontains=q) | Q(note__icontains=q))
    return render(request, "integrations_tdsynnex/commandes.html", {
        "page": Paginator(liste, 30).get_page(request.GET.get("page")), "statut": statut, "q": q,
        "statuts": CommandeTDSynnex.STATUTS,
    })


@ecran
def commande(request, pk):
    return render(request, "integrations_tdsynnex/commande.html",
                  {"commande": get_object_or_404(CommandeTDSynnex.objects.select_related("client"), pk=pk)})


@ecran
def clients(request):
    filtre = request.GET.get("filtre", "")
    liens = LienExterne.objects.filter(integration="tdsynnex", genre="client").select_related("client").order_by("libelle")
    if filtre == "a_rattacher":
        liens = liens.filter(client__isnull=True)
    return render(request, "integrations_tdsynnex/clients.html", {
        "page": Paginator(liens, 50).get_page(request.GET.get("page")), "filtre": filtre,
        "clients": Client.objects.order_by("nom").only("pk", "nom", "code_client"),
    })


@ecran
@require_POST
def rattacher(request, pk):
    lien = get_object_or_404(LienExterne, pk=pk, integration="tdsynnex", genre="client")
    client_id = request.POST.get("client") or None
    lien.client = get_object_or_404(Client, pk=client_id) if client_id else None
    lien.save(update_fields=["client", "modifie_le"])
    CommandeTDSynnex.objects.filter(client_externe=lien.id_externe).update(client=lien.client)
    if lien.client:
        messages.success(request, (_("%(libelle)s est rattaché à %(nom)s.") % {"libelle": lien.libelle, "nom": lien.client.nom}))
    else:
        messages.success(request, (_("%(libelle)s n'est plus rattaché.") % {"libelle": lien.libelle}))
    return redirect(request.POST.get("suivant") if str(request.POST.get("suivant", "")).startswith("/integrations/")
                    else "tdsynnex_clients")
