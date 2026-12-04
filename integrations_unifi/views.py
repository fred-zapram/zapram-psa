"""/integrations/unifi/ : sites UniFi et leur rattachement aux clients.

Le middleware des intégrations a déjà vérifié que le connecteur est activé et que le module
Support est ouvert au compte. Ces écrans ne lisent que la base : l'API n'est appelée que par la synchro.
"""
from django.contrib import messages
from django.shortcuts import get_object_or_404, redirect, render
from django.views.decorators.http import require_POST

from clients.models import Client
from espace.views import ecran, suivant
from integrations.execution import lancer
from integrations.models import LienExterne
from integrations.registre import connecteur

from .connecteur import GENRE, presenter
from django.utils.translation import gettext as _


def _liens():
    return LienExterne.objects.filter(integration="unifi", genre=GENRE).select_related("client")


@ecran
def sites(request):
    vue = request.GET.get("vue", "tous")
    toutes = [presenter(lien) for lien in _liens().order_by("libelle")]
    filtres = {
        "tous": toutes,
        "a_rattacher": [r for r in toutes if r["lien"].client_id is None],
        "alertes": [r for r in toutes if r["ton"] == "alerte"],
    }
    if vue not in filtres:
        vue = "tous"
    lignes = filtres[vue]
    c = connecteur("unifi")
    return render(request, "integrations_unifi/sites.html", {
        "lignes": lignes, "vue": vue,
        "onglets": [("tous", _("Tous"), len(filtres["tous"])),
                    ("a_rattacher", _("À rattacher"), len(filtres["a_rattacher"])),
                    ("alertes", _("En alerte"), len(filtres["alertes"]))],
        "clients": Client.objects.exclude(statut=Client.Statut.ANCIEN).only("pk", "nom", "code_client"),
        "integration": c.integration,
    })


@ecran
@require_POST
def rattacher(request, pk):
    lien = get_object_or_404(_liens(), pk=pk)
    valeur = request.POST.get("client") or ""
    lien.client = get_object_or_404(Client, pk=valeur) if valeur else None
    lien.save(update_fields=["client", "modifie_le"])
    if lien.client:
        messages.success(request, (_("« %(libelle)s » est rattaché à %(client)s.") % {"libelle": lien.libelle, "client": lien.client}))
    else:
        messages.info(request, (_("« %(libelle)s » n'est plus rattaché à un client.") % {"libelle": lien.libelle}))
    return redirect(suivant(request, "/integrations/unifi/"))


@ecran
@require_POST
def actualiser(request):
    journal = lancer(connecteur("unifi"), "sites", par=request.user)
    if journal.statut == "erreur":
        messages.error(request, journal.message)
    else:
        messages.success(request, (_("Sites UniFi relus : %(message)s") % {"message": journal.message}))
    return redirect(suivant(request, "/integrations/unifi/"))
