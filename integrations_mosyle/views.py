"""Lien Mosyle d'un client et synchronisation de ce seul client (/integrations/mosyle/…).

L'accès (connecteur activé, module Support ouvert au compte) est contrôlé par integrations.middleware.
"""
from django.contrib import messages
from django.shortcuts import get_object_or_404, redirect
from django.views.decorators.http import require_POST

from clients.models import Client
from espace.views import ecran
from integrations.execution import lancer
from integrations.registre import connecteur

from .forms import LienMosyleForm
from .models import LienMosyle
from django.utils.translation import gettext as _


def _synchroniser(request, client):
    """Synchro « appareils » limitée à ce client, écrite au journal comme les autres."""
    c = connecteur("mosyle")
    c.limiter_a = client
    journal = lancer(c, "appareils", par=request.user)
    lien = LienMosyle.objects.filter(client=client).first()
    if journal.statut == "erreur" and not (lien and lien.en_erreur):
        messages.error(request, (_("Mosyle : %(message)s") % {"message": journal.message}))
    elif lien and lien.en_erreur:
        messages.error(request, (_("Mosyle : %(dernier_resultat)s") % {"dernier_resultat": lien.dernier_resultat}))
    elif lien:
        messages.success(request, (_("Mosyle : %(dernier_resultat)s") % {"dernier_resultat": lien.dernier_resultat}))


@ecran
@require_POST
def lien(request, pk):
    client = get_object_or_404(Client, pk=pk)
    instance = LienMosyle.objects.filter(client=client).first() or LienMosyle(client=client)
    if request.POST.get("retirer"):
        if instance.pk:
            instance.delete()
        client.appareils_mosyle.all().delete()
        messages.success(request, _("Lien Mosyle retiré, appareils effacés de la fiche."))
        return redirect("client", client.pk)
    form = LienMosyleForm(request.POST, instance=instance)
    if not form.is_valid():
        messages.error(request, _("Lien Mosyle non enregistré : vérifiez les champs."))
        return redirect("client", client.pk)
    form.save()
    _synchroniser(request, client)
    return redirect(f"/clients/{client.pk}/#appareils")


@ecran
@require_POST
def synchroniser_client(request, pk):
    client = get_object_or_404(Client, pk=pk, lien_mosyle__isnull=False)
    _synchroniser(request, client)
    return redirect(f"/clients/{client.pk}/#appareils")
