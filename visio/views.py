"""Boutons « Lancer une visio » du ticket et « Visio » du rendez-vous."""
from django.contrib import messages
from django.http import Http404
from django.shortcuts import get_object_or_404, redirect
from django.views.decorators.http import require_POST

from commandes.models import RendezVous
from espace.views import ecran
from integrations.base import ErreurConnecteur
from support.models import Ticket

from . import outils, services


def _connecteur(request):
    actifs = outils.actifs()
    if not actifs:
        raise Http404("Aucun outil de visio activé")
    return outils.actif(request.POST.get("outil") or actifs[0].code)


@ecran
@require_POST
def visio_ticket(request, numero):
    t = get_object_or_404(Ticket.objects.select_related("client", "demandeur"), numero=numero)
    connecteur = _connecteur(request)
    if connecteur is None:
        messages.error(request, "Cet outil de visio n'est pas activé.")
        return redirect("ticket", numero=numero)
    try:
        visio = services.lancer(t, request.user, connecteur, envoyer=bool(request.POST.get("envoyer")))
    except ErreurConnecteur as e:
        messages.error(request, f"Visio non créée : {e}")
    else:
        messages.success(request, f"Visio {connecteur.nom} créée"
                         + (f" et envoyée à {t.email_contact}." if visio.envoyee_au_client else "."))
    return redirect("ticket", numero=numero)


@ecran
@require_POST
def visio_rdv(request, pk):
    rdv = get_object_or_404(RendezVous.objects.select_related("bon_commande__client"), pk=pk)
    connecteur = _connecteur(request)
    if connecteur is None:
        messages.error(request, "Cet outil de visio n'est pas activé.")
        return redirect("bon_commande", pk=rdv.bon_commande_id)
    try:
        _, avertissement = services.pour_rendez_vous(rdv, request.user, connecteur)
    except ErreurConnecteur as e:
        messages.error(request, f"Visio non créée : {e}")
    else:
        if avertissement:
            messages.warning(request, f"Visio {connecteur.nom} créée. {avertissement}")
        else:
            messages.success(request, f"Visio {connecteur.nom} créée"
                             + (" et ajoutée à l'événement de l'agenda Nextcloud." if rdv.agenda_ok else "."))
    return redirect("bon_commande", pk=rdv.bon_commande_id)
