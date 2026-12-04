"""Écrans de l'option « pennylane » (PSA_OPTIONS) : trésorerie, factures fournisseurs, export FEC,
demande de mandat de prélèvement. Sans l'option : 404. Accès : comme les autres écrans Pennylane
(connecteur activé, module Commercial) ; l'export FEC est en plus réservé aux administrateurs."""
from datetime import date
from urllib.parse import quote
from decimal import Decimal

from django.contrib import messages
from django.core.exceptions import PermissionDenied
from django.db.models import Q
from django.http import Http404
from django.shortcuts import get_object_or_404, redirect, render
from django.views.decorators.http import require_POST

from clients.models import Client
from espace.views import ecran, suivant
from integrations.base import ErreurConnecteur

from . import finance
from .models import ExportFec, Transaction
from .views import _connecteur, _journaliser


def _avec_option(vue):
    def enveloppe(request, *args, **kwargs):
        if not finance.option_active():
            raise Http404
        return vue(request, *args, **kwargs)
    enveloppe.__name__ = vue.__name__
    enveloppe.__doc__ = vue.__doc__
    return enveloppe


@ecran
@_avec_option
def tresorerie(request):
    comptes, total = finance.tresorerie()
    operations = Transaction.objects.select_related("compte", "client")
    vue = request.GET.get("vue", "toutes")
    if vue == "a_justifier":
        operations = operations.filter(a_justifier=True)
    compte = request.GET.get("compte", "")
    if compte.isdigit():
        operations = operations.filter(compte_id=int(compte))
    q = request.GET.get("q", "").strip()
    if q:
        operations = operations.filter(Q(libelle__icontains=q) | Q(client__nom__icontains=q))
    a_payer = finance.a_payer()
    from .models import Document
    a_encaisser = Document.objects.filter(genre=Document.Genre.FACTURE, brouillon=False, payee=False).exclude(
        statut__in=("cancelled", "archived", "credit_note"))
    return render(request, "integrations_pennylane/tresorerie.html", {
        "connecteur": _connecteur(), "comptes": comptes, "total": total, "operations": operations[:300],
        "vue": vue, "compte": compte, "q": q,
        "onglets": [("toutes", "Toutes les opérations", Transaction.objects.count()),
                    ("a_justifier", "À justifier", Transaction.objects.filter(a_justifier=True).count())],
        "reste": "".join(f"&{k}={quote(v)}" for k, v in (("compte", compte), ("q", q)) if v),
        "nb_a_justifier": Transaction.objects.filter(a_justifier=True).count(),
        "a_payer": sum((f.reste_ttc or Decimal("0") for f in a_payer), Decimal("0")),
        "a_encaisser": sum((d.reste_ttc or Decimal("0") for d in a_encaisser), Decimal("0")),
    })


ONGLETS_ACHATS = (("a_payer", "À payer"), ("retard", "En retard"), ("toutes", "Toutes"))


@ecran
@_avec_option
def achats(request):
    from .models import FactureFournisseur
    vue = request.GET.get("vue", "a_payer")
    if vue not in dict(ONGLETS_ACHATS):
        vue = "a_payer"
    impayees = list(finance.a_payer())
    filtres = {
        "a_payer": impayees,
        "retard": [f for f in impayees if f.en_retard],
        "toutes": list(FactureFournisseur.objects.order_by("-date", "-pk")[:300]),
    }
    liste = filtres[vue]
    q = request.GET.get("q", "").strip().lower()
    if q:
        liste = [f for f in liste if q in f.fournisseur.lower() or q in f.numero.lower() or q in f.libelle.lower()]
    for f in liste:
        f.fiche_fournisseur = finance.fournisseur_psa(f)
    return render(request, "integrations_pennylane/achats.html", {
        "connecteur": _connecteur(), "vue": vue, "q": request.GET.get("q", ""), "factures": liste[:300],
        "onglets": [(k, lib, len(filtres[k])) for k, lib in ONGLETS_ACHATS],
        "a_payer": sum((f.reste_ttc or Decimal("0") for f in impayees), Decimal("0")),
        "en_retard": sum((f.reste_ttc or Decimal("0") for f in impayees if f.en_retard), Decimal("0")),
        "nb_retard": len(filtres["retard"]),
    })


def _admin(request):
    if not request.user.is_superuser:
        raise PermissionDenied


@ecran
@_avec_option
def comptabilite(request):
    _admin(request)
    debut, fin = finance.periode_par_defaut()
    return render(request, "integrations_pennylane/comptabilite.html", {
        "connecteur": _connecteur(), "exports": ExportFec.objects.select_related("demande_par")[:20],
        "debut": debut, "fin": fin})


def _date_postee(request, nom):
    try:
        return date.fromisoformat(request.POST.get(nom, ""))
    except ValueError:
        return None


@ecran
@_avec_option
@require_POST
def demander_fec(request):
    _admin(request)
    c = _connecteur()
    debut, fin = _date_postee(request, "debut"), _date_postee(request, "fin")
    if not (debut and fin):
        messages.error(request, "Indiquer le début et la fin de la période.")
        return redirect("pennylane_comptabilite")
    libelle = f"FEC du {debut:%d/%m/%Y} au {fin:%d/%m/%Y}"
    try:
        finance.demander_fec(c.api(), debut, fin, request.user)
    except ErreurConnecteur as e:
        _journaliser(c, "export_fec", libelle, request.user, False, str(e))
        messages.error(request, str(e))
    else:
        _journaliser(c, "export_fec", libelle, request.user, True, f"{libelle} demandé à Pennylane.")
        messages.success(request, f"{libelle} demandé à Pennylane : il sera prêt dans quelques instants.")
    return redirect("pennylane_comptabilite")


@ecran
@_avec_option
def telecharger_fec(request, pk):
    _admin(request)
    export = get_object_or_404(ExportFec, pk=pk)
    try:
        return redirect(finance.lien_fec(_connecteur().api(), export))
    except ErreurConnecteur as e:
        messages.error(request, str(e))
        return redirect("pennylane_comptabilite")


@ecran
@_avec_option
@require_POST
def demander_mandat(request, pk):
    client = get_object_or_404(Client, pk=pk)
    c = _connecteur()
    retour = suivant(request, f"/clients/{client.pk}/")
    libelle = f"Mandat de prélèvement pour {client.code_client}"
    try:
        destinataires = finance.demander_mandat(c.api(), client)
    except ErreurConnecteur as e:
        _journaliser(c, "demande_mandat", libelle, request.user, False, str(e))
        messages.error(request, str(e))
        return redirect(retour)
    texte = f"Pennylane envoie la demande de mandat de prélèvement à {', '.join(destinataires)}."
    _journaliser(c, "demande_mandat", libelle, request.user, True, texte)
    messages.success(request, texte)
    return redirect(retour)
