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
from django.utils.translation import gettext as _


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
        messages.error(request, _("Cet outil de visio n'est pas activé."))
        return redirect("ticket", numero=numero)
    try:
        visio = services.lancer(t, request.user, connecteur, envoyer=bool(request.POST.get("envoyer")))
    except ErreurConnecteur as e:
        messages.error(request, (_("Visio non créée : %(e)s") % {"e": e}))
    else:
        messages.success(request, (_("Visio %(nom)s créée") % {"nom": connecteur.nom})
                         + ((_(" et envoyée à %(email_contact)s.") % {"email_contact": t.email_contact}) if visio.envoyee_au_client else "."))
    return redirect("ticket", numero=numero)


@ecran
@require_POST
def visio_rdv(request, pk):
    rdv = get_object_or_404(RendezVous.objects.select_related("bon_commande__client"), pk=pk)
    connecteur = _connecteur(request)
    if connecteur is None:
        messages.error(request, _("Cet outil de visio n'est pas activé."))
        return redirect("bon_commande", pk=rdv.bon_commande_id)
    try:
        _x, avertissement = services.pour_rendez_vous(rdv, request.user, connecteur)
    except ErreurConnecteur as e:
        messages.error(request, (_("Visio non créée : %(e)s") % {"e": e}))
    else:
        if avertissement:
            messages.warning(request, (_("Visio %(nom)s créée. %(avertissement)s") % {"nom": connecteur.nom, "avertissement": avertissement}))
        else:
            messages.success(request, (_("Visio %(nom)s créée") % {"nom": connecteur.nom})
                             + (_(" et ajoutée à l'événement de l'agenda Nextcloud.") if rdv.agenda_ok else "."))
    return redirect("bon_commande", pk=rdv.bon_commande_id)
