"""Écrans Pax8 (/integrations/pax8/…), ouverts au module Produits et services."""
import re

from django.contrib import messages
from django.core.paginator import Paginator
from django.db.models import Q
from django.http import Http404
from django.shortcuts import get_object_or_404, redirect, render
from django.views.decorators.http import require_POST

from clients.models import Client
from espace.views import ecran, suivant
from integrations.base import ErreurConnecteur
from integrations.models import LienExterne
from integrations.registre import connecteur

from .models import AbonnementPax8
from django.utils.translation import gettext as _


def _pax8():
    return connecteur("pax8")


@ecran
def catalogue(request):
    q = request.GET.get("q", "").strip()
    try:
        page = max(1, int(request.GET.get("page", 1)))
    except ValueError:
        page = 1
    produits, pagination, erreur = [], {}, ""
    recherche = bool(q or request.GET.get("tout"))
    if recherche:
        try:
            produits, pagination = _pax8().rechercher(q, page=page)
        except ErreurConnecteur as e:
            erreur = str(e)
    total_pages = int(pagination.get("totalPages") or 1)
    return render(request, "integrations_pax8/catalogue.html", {
        "q": q, "produits": produits, "erreur": erreur, "recherche": recherche, "page": page,
        "total_pages": total_pages, "total": pagination.get("totalElements"), "tout": request.GET.get("tout", ""),
        "precedente": page - 1 if page > 1 else None, "suivante": page + 1 if page < total_pages else None})


@ecran
def prix(request, produit_id):
    if not re.fullmatch(r"[0-9a-fA-F-]{8,64}", produit_id):
        raise Http404
    lignes, erreur = [], ""
    try:
        lignes = _pax8().prix(produit_id)
    except ErreurConnecteur as e:
        erreur = str(e)
    return render(request, "integrations_pax8/prix.html", {
        "lignes": lignes, "erreur": erreur, "nom": request.GET.get("nom", "")[:200],
        "retour": suivant(request, "/integrations/pax8/")})


@ecran
def abonnements(request):
    q = request.GET.get("q", "").strip()
    vue = request.GET.get("vue", "actifs")
    liste = AbonnementPax8.objects.select_related("client")
    if vue == "actifs":
        liste = liste.filter(statut__in=("Active", "Trial"))
    elif vue == "a_rattacher":
        liste = liste.filter(client__isnull=True)
    if q:
        liste = liste.filter(Q(produit__icontains=q) | Q(client__nom__icontains=q))
    return render(request, "integrations_pax8/abonnements.html", {
        "page": Paginator(liste.order_by("client__nom", "produit"), 50).get_page(request.GET.get("page")),
        "q": q, "vue": vue})


@ecran
def societes(request):
    filtre = request.GET.get("filtre", "")
    liens = (LienExterne.objects.filter(integration="pax8", genre="client").select_related("client")
             .order_by("libelle"))
    if filtre == "a_rattacher":
        liens = liens.filter(client__isnull=True)
    return render(request, "integrations_pax8/societes.html", {
        "page": Paginator(liens, 50).get_page(request.GET.get("page")), "filtre": filtre,
        "clients": Client.objects.order_by("nom").only("pk", "nom", "code_client")})


@ecran
@require_POST
def rattacher(request, pk):
    lien = get_object_or_404(LienExterne, pk=pk, integration="pax8", genre="client")
    client_id = request.POST.get("client") or None
    lien.client = get_object_or_404(Client, pk=client_id) if client_id else None
    lien.donnees = {**(lien.donnees or {}), "manuel": True}
    lien.save(update_fields=["client", "donnees", "modifie_le"])
    AbonnementPax8.objects.filter(societe_externe=lien.id_externe).update(client=lien.client)
    if lien.client:
        messages.success(request, _("%(societe)s est rattachée à %(nom)s.") % {"societe": lien.libelle, "nom": lien.client.nom})
    else:
        messages.success(request, _("%(societe)s n'est plus rattachée.") % {"societe": lien.libelle})
    cible = str(request.POST.get("suivant", ""))
    return redirect(cible if cible.startswith("/integrations/pax8/") else "pax8_societes")
