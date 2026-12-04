"""Écrans Pennylane, sous /integrations/pennylane/ (connecteur activé et module Commercial ouvert :
contrôlé par integrations.middleware)."""
from decimal import Decimal

from django.contrib import messages
from django.db.models import Q
from django.http import Http404
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.views.decorators.http import require_POST

from clients.models import Client
from commercial.models import Proposition
from espace.views import ecran, suivant
from integrations.base import ErreurConnecteur
from integrations.models import JournalSynchro
from integrations.registre import connecteur as trouver

from . import finance, services
from .models import Document
from django.utils.translation import gettext as _, gettext_lazy


def _connecteur():
    c = trouver("pennylane")
    if c is None:
        raise Http404
    return c


def _journaliser(c, action, libelle, par, ok, message):
    """Trace d'une action ponctuelle vers Pennylane dans le journal commun des intégrations."""
    JournalSynchro.objects.create(
        integration=c.integration, action=action, libelle=libelle, sens="sortant", origine="manuel",
        statut="ok" if ok else "erreur", par=par, message=message[:1000], fin=timezone.now(),
        crees=1 if ok else 0, erreurs=0 if ok else 1)


ONGLETS = (
    ("a_encaisser", gettext_lazy("À encaisser")),
    ("retard", gettext_lazy("En retard")),
    ("factures", gettext_lazy("Toutes les factures")),
    ("devis", gettext_lazy("Devis")),
)


@ecran
def factures(request):
    vue = request.GET.get("vue", "a_encaisser")
    if vue not in dict(ONGLETS):
        vue = "a_encaisser"
    base = Document.objects.select_related("client", "proposition")
    impayees = base.filter(genre=Document.Genre.FACTURE, brouillon=False, payee=False).exclude(
        statut__in=("cancelled", "archived", "credit_note"))
    filtres = {
        "a_encaisser": impayees,
        "retard": impayees.filter(statut="late"),
        "factures": base.filter(genre=Document.Genre.FACTURE),
        "devis": base.filter(genre=Document.Genre.DEVIS),
    }
    liste = filtres[vue]
    q = request.GET.get("q", "").strip()
    if q:
        liste = liste.filter(Q(numero__icontains=q) | Q(libelle__icontains=q) | Q(client__nom__icontains=q)
                             | Q(client__code_client__icontains=q))
    devis_attente = list(base.filter(genre=Document.Genre.DEVIS, statut="pending"))
    a_encaisser = sum((f.reste_ttc or Decimal("0") for f in impayees), Decimal("0"))
    en_retard = sum((f.reste_ttc or Decimal("0") for f in impayees if f.en_retard), Decimal("0"))
    c = _connecteur()
    return render(request, "integrations_pennylane/factures.html", {
        "connecteur": c, "vue": vue, "onglets": [(k, lib, filtres[k].count()) for k, lib in ONGLETS], "documents": liste[:300], "q": q,
        "a_encaisser": a_encaisser, "en_retard": en_retard,
        "nb_retard": sum(1 for f in impayees if f.en_retard),
        "sans_client": Document.objects.filter(client=None).count(),
        "a_rattacher": services.liens().filter(client=None).count(),
        "devis_attente": sum((d.montant_ht or Decimal("0") for d in devis_attente), Decimal("0")),
        "nb_devis_attente": len(devis_attente),
        "derniere": c.integration.synchro_le,
        "finance": finance.option_active(),
    })


@ecran
def clients(request):
    """Clients Pennylane sans fiche dans le PSA : à rattacher à la main."""
    a_rattacher = services.liens().filter(client=None).order_by("libelle")
    rattaches = services.liens().exclude(client=None).select_related("client").order_by("libelle")
    deja = set(rattaches.values_list("client_id", flat=True))
    candidats = Client.objects.exclude(pk__in=deja).order_by("nom").only("pk", "nom", "code_client")
    return render(request, "integrations_pennylane/clients.html", {
        "connecteur": _connecteur(), "a_rattacher": a_rattacher, "rattaches": rattaches,
        "candidats": candidats})


@ecran
@require_POST
def rattacher(request, lien_pk):
    lien = get_object_or_404(services.liens(), pk=lien_pk)
    if request.POST.get("client"):
        client = get_object_or_404(Client, pk=request.POST["client"])
        if services.liens().filter(client=client).exclude(pk=lien.pk).exists():
            messages.error(request, (_("%(nom)s est déjà rattaché à un autre client Pennylane.") % {"nom": client.nom}))
            return redirect("pennylane_clients")
        lien.client = client
        lien.save(update_fields=["client", "modifie_le"])
        Document.objects.filter(pennylane_client_id=int(lien.id_externe)).update(client=client)
        messages.success(request, (_("« %(libelle)s » rattaché à %(nom)s (%(code_client)s).") % {"libelle": lien.libelle, "nom": client.nom, "code_client": client.code_client}))
    else:
        lien.client = None
        lien.save(update_fields=["client", "modifie_le"])
        Document.objects.filter(pennylane_client_id=int(lien.id_externe)).update(client=None)
        messages.success(request, (_("« %(libelle)s » détaché.") % {"libelle": lien.libelle}))
    return redirect("pennylane_clients")


@ecran
@require_POST
def envoyer_client(request, pk):
    client = get_object_or_404(Client, pk=pk)
    c = _connecteur()
    retour = suivant(request, f"/clients/{client.pk}/")
    try:
        lien, cree = services.pousser_client(c.api(), client)
    except ErreurConnecteur as e:
        _journaliser(c, "envoi_client", (_("Envoi de %(code_client)s") % {"code_client": client.code_client}), request.user, False, str(e))
        messages.error(request, str(e))
        return redirect(retour)
    texte = ((_("%(nom)s créé dans Pennylane (référence %(code_client)s).") % {"nom": client.nom, "code_client": client.code_client}) if cree
             else (_("Coordonnées de %(nom)s mises à jour dans Pennylane.") % {"nom": client.nom}))
    _journaliser(c, "envoi_client", (_("Envoi de %(code_client)s") % {"code_client": client.code_client}), request.user, True, texte)
    messages.success(request, texte)
    return redirect(retour)


@ecran
@require_POST
def envoyer_proposition(request, pk):
    prop = get_object_or_404(Proposition.objects.select_related("opportunite__client"), pk=pk)
    c = _connecteur()
    try:
        document = services.envoyer_proposition(
            c.api(), prop, taux_tva=c.reglage("tva") or "FR_200",
            creer_client=bool(c.reglage("envoi_auto_clients", True)))
    except ErreurConnecteur as e:
        _journaliser(c, "envoi_devis", (_("Devis depuis %(numero)s") % {"numero": prop.numero}), request.user, False, str(e))
        messages.error(request, str(e))
        return redirect("proposition", pk=prop.pk)
    texte = (_("Devis créé dans Pennylane%(valeur)s.") % {"valeur": f' ({document.numero})' if document.numero else ''})
    _journaliser(c, "envoi_devis", (_("Devis depuis %(numero)s") % {"numero": prop.numero}), request.user, True, texte)
    messages.success(request, texte + _(" Il s'envoie au client depuis Pennylane."))
    return redirect("proposition", pk=prop.pk)


@ecran
def pdf(request, pk):
    document = get_object_or_404(Document, pk=pk)
    try:
        return redirect(services.lien_pdf(_connecteur().api(), document))
    except ErreurConnecteur as e:
        messages.error(request, str(e))
        return redirect(suivant(request, "/integrations/pennylane/factures/"))
