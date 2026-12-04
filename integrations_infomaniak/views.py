"""Écrans Infomaniak (/integrations/infomaniak/…), ouverts au module Support."""
from django.contrib import messages
from django.core.paginator import Paginator
from django.db.models import Count, Q
from django.shortcuts import get_object_or_404, redirect, render
from django.views.decorators.http import require_POST

from clients.models import Client
from espace.views import ecran
from integrations.models import LienExterne

from .models import ProduitInfomaniak
from django.utils.translation import gettext as _


@ecran
def produits(request):
    q = request.GET.get("q", "").strip()
    vue = request.GET.get("vue", "tous")
    liste = ProduitInfomaniak.objects.select_related("client")
    if vue == "a_rattacher":
        liste = liste.filter(client__isnull=True)
    elif vue == "echeances":
        liste = liste.filter(expire_le__isnull=False).order_by("expire_le")
    if q:
        liste = liste.filter(Q(nom__icontains=q) | Q(nom_interne__icontains=q) | Q(client__nom__icontains=q)
                             | Q(service__icontains=q))
    return render(request, "integrations_infomaniak/produits.html", {
        "page": Paginator(liste, 50).get_page(request.GET.get("page")), "q": q, "vue": vue})


@ecran
def comptes(request):
    filtre = request.GET.get("filtre", "")
    liens = (LienExterne.objects.filter(integration="infomaniak", genre="compte").select_related("client")
             .order_by("libelle"))
    if filtre == "a_rattacher":
        liens = liens.filter(client__isnull=True)
    page = Paginator(liens, 50).get_page(request.GET.get("page"))
    nombres = dict(ProduitInfomaniak.objects.filter(compte_externe__in=[l.id_externe for l in page])
                   .values_list("compte_externe").annotate(n=Count("id")))
    for l in page:
        l.nombre_produits = nombres.get(l.id_externe, 0)
    return render(request, "integrations_infomaniak/comptes.html", {
        "page": page, "filtre": filtre, "clients": Client.objects.order_by("nom").only("pk", "nom", "code_client")})


@ecran
@require_POST
def rattacher(request, pk):
    lien = get_object_or_404(LienExterne, pk=pk, integration="infomaniak", genre="compte")
    client_id = request.POST.get("client") or None
    lien.client = get_object_or_404(Client, pk=client_id) if client_id else None
    lien.donnees = {**(lien.donnees or {}), "manuel": True}
    lien.save(update_fields=["client", "donnees", "modifie_le"])
    ProduitInfomaniak.objects.filter(compte_externe=lien.id_externe).update(client=lien.client)
    if lien.client:
        messages.success(request, _("%(compte)s est rattaché à %(nom)s.") % {"compte": lien.libelle, "nom": lien.client.nom})
    else:
        messages.success(request, _("%(compte)s n'est plus rattaché.") % {"compte": lien.libelle})
    cible = str(request.POST.get("suivant", ""))
    return redirect(cible if cible.startswith("/integrations/infomaniak/") else "infomaniak_comptes")
