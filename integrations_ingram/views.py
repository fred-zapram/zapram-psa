"""Écrans Ingram Micro (/integrations/ingram/…), ouverts au module Produits/Services."""
from django.contrib import messages
from django.core.paginator import Paginator
from django.db.models import Q
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.views.decorators.http import require_POST

from clients.models import Client
from espace.views import ecran
from integrations.base import ErreurConnecteur
from integrations.models import LienExterne
from integrations.registre import connecteur

from .models import CommandeIngram
from django.utils.translation import gettext as _

PAR_PAGE = 25


def _ingram():
    return connecteur("ingram")


@ecran
def catalogue(request):
    """Recherche dans le catalogue Ingram, avec prix d'achat et stock en direct."""
    q = request.GET.get("q", "").strip()
    try:
        page = max(1, int(request.GET.get("page", 1)))
    except ValueError:
        page = 1
    produits, total, erreur = [], 0, ""
    if q:
        api = _ingram().api
        try:
            produits, total = api.rechercher(q, page=page, par_page=PAR_PAGE)
            prix = api.prix_et_dispo([p["reference"] for p in produits])
            for p in produits:
                p["offre"] = prix.get(p["reference"])
        except ErreurConnecteur as e:
            erreur = str(e)
    pages = -(-total // PAR_PAGE) if total else 0
    return render(request, "integrations_ingram/catalogue.html", {
        "q": q, "produits": produits, "total": total, "erreur": erreur, "page": page,
        "precedente": page - 1 if page > 1 else None, "suivante": page + 1 if page < pages else None,
        "pages": pages,
    })


@ecran
def commandes(request):
    statut = request.GET.get("statut", "")
    q = request.GET.get("q", "").strip()
    qs = CommandeIngram.objects.select_related("client")
    if statut in dict(CommandeIngram.STATUTS):
        qs = qs.filter(statut=statut)
    if q:
        qs = qs.filter(Q(numero__icontains=q) | Q(reference__icontains=q) | Q(client_final__icontains=q)
                       | Q(client__nom__icontains=q) | Q(fabricant__icontains=q))
    onglets = [("", "Toutes")] + list(CommandeIngram.STATUTS)
    return render(request, "integrations_ingram/commandes.html", {
        "commandes": Paginator(qs, 50).get_page(request.GET.get("page")),
        "statut": statut, "q": q, "onglets": onglets,
        "a_rattacher": CommandeIngram.objects.filter(client__isnull=True).count(),
        "derniere_synchro": _ingram().integration.synchro_le,
    })


@ecran
def commande(request, numero):
    cmd = get_object_or_404(CommandeIngram.objects.select_related("client"), numero=numero)
    return render(request, "integrations_ingram/commande.html", {
        "cmd": cmd, "clients": Client.objects.only("pk", "nom", "code_client").order_by("nom"),
    })


@ecran
@require_POST
def rattacher(request, numero):
    """Rattache la commande à un client et retient le client final pour les commandes suivantes."""
    cmd = get_object_or_404(CommandeIngram, numero=numero)
    client = Client.objects.filter(pk=request.POST.get("client") or None).first()
    cmd.client = client
    cmd.save(update_fields=["client", "modifie_le"])
    n = 0
    if cmd.client_final:
        lien, _x = LienExterne.objects.update_or_create(
            integration="ingram", genre="client", id_externe=cmd.client_final.upper()[:200],
            defaults={"libelle": cmd.client_final[:255], "client": client, "vu_le": timezone.now()})
        if client:
            n = CommandeIngram.objects.filter(client__isnull=True, client_final__iexact=cmd.client_final).update(client=client)
    if client:
        suite = (_(" et %(n)s autre(s) commande(s) de « %(client_final)s »") % {"n": n, "client_final": cmd.client_final}) if n else ""
        messages.success(request, (_("Commande %(numero)s%(suite)s rattachée à %(nom)s.") % {"numero": cmd.numero, "suite": suite, "nom": client.nom}))
    else:
        messages.success(request, (_("Commande %(numero)s détachée.") % {"numero": cmd.numero}))
    return redirect("ingram_commande", numero=cmd.numero)
