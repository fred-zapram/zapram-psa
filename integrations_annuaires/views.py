"""Annuaire d'un client depuis sa fiche (/integrations/annuaires/…).

L'accès (connecteur activé, module Support ouvert au compte) est contrôlé par integrations.middleware.
"""
from pathlib import Path

from django.contrib import messages
from django.http import HttpResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.views.decorators.http import require_POST

from clients.models import Client
from espace.views import ecran
from integrations.base import ErreurConnecteur
from integrations.execution import lancer
from integrations.registre import connecteur

from .forms import SourceAnnuaireForm
from .models import SourceAnnuaire
from django.utils.translation import gettext as _

ANCRE = "#annuaire"
SCRIPT = Path(__file__).parent / "scripts" / "Synchroniser-AnnuaireZapram.ps1"


def _retour(client):
    return redirect(f"/clients/{client.pk}/{ANCRE}")


def _synchroniser(request, source):
    if source.par_poussee:
        messages.info(request, _("Cet annuaire envoie ses changements lui-même (SCIM) : rien à relire."))
        return
    c = connecteur("annuaires")
    c.limiter_a = source.client
    journal = lancer(c, "annuaires", par=request.user)
    source.refresh_from_db()
    if journal.statut == "erreur" and not source.en_erreur:
        messages.error(request, (_("Annuaire : %(message)s") % {"message": journal.message}))
    elif source.en_erreur:
        messages.error(request, (_("Annuaire : %(dernier_resultat)s") % {"dernier_resultat": source.dernier_resultat}))
    else:
        messages.success(request, (_("Annuaire : %(dernier_resultat)s") % {"dernier_resultat": source.dernier_resultat}))


@ecran
@require_POST
def source(request, pk):
    client = get_object_or_404(Client, pk=pk)
    instance = SourceAnnuaire.objects.filter(client=client).first() or SourceAnnuaire(client=client)
    if request.POST.get("retirer"):
        if instance.pk:
            instance.delete()
        messages.success(request, _("Annuaire détaché. Les contacts restent sur la fiche, ils ne sont plus tenus à jour."))
        return _retour(client)
    ancien_type = instance.type if instance.pk else None
    form = SourceAnnuaireForm(request.POST, instance=instance)
    if not form.is_valid():
        erreurs = " ".join(str(e) for liste in form.errors.values() for e in liste)
        messages.error(request, (_("Annuaire non enregistré : %(erreurs)s") % {"erreurs": erreurs}))
        return _retour(client)
    source = form.save()
    if ancien_type and ancien_type != source.type:
        # Autre annuaire : les identifiants changent, les anciens liens ne valent plus rien.
        source.membres.all().delete()
    messages.success(request, _("Annuaire enregistré."))
    if source.active and not source.par_poussee:
        _synchroniser(request, source)
    return _retour(client)


@ecran
@require_POST
def synchroniser_client(request, pk):
    source = get_object_or_404(SourceAnnuaire, client_id=pk)
    _synchroniser(request, source)
    return _retour(source.client)


@ecran
@require_POST
def tester_client(request, pk):
    source = get_object_or_404(SourceAnnuaire, client_id=pk)
    try:
        messages.success(request, connecteur("annuaires").tester_source(source))
    except ErreurConnecteur as e:
        messages.error(request, (_("Annuaire : %(e)s") % {"e": e}))
    return _retour(source.client)


@ecran
@require_POST
def jeton(request, pk):
    """Nouveau jeton SCIM, affiché une seule fois (jamais en session ni dans un message)."""
    source = get_object_or_404(SourceAnnuaire, client_id=pk)
    if not source.par_poussee:
        messages.error(request, _("Le jeton ne sert qu'aux annuaires SCIM et Active Directory."))
        return _retour(source.client)
    valeur = source.nouveau_jeton()
    reponse = render(request, "integrations_annuaires/jeton.html", {
        "source": source, "client": source.client, "jeton": valeur,
        "url_scim": request.build_absolute_uri("/integrations/annuaires/scim/v2/"),
    })
    reponse["Cache-Control"] = "no-store"
    return reponse


@ecran
def script_ad(request):
    """Script PowerShell pour Datto RMM, avec l'adresse SCIM du PSA ; le jeton n'y figure jamais."""
    texte = SCRIPT.read_text(encoding="utf-8").replace(
        "__URL_SCIM__", request.build_absolute_uri("/integrations/annuaires/scim/v2/"))
    reponse = HttpResponse(texte.encode("utf-8-sig"), content_type="text/plain; charset=utf-8")
    reponse["Content-Disposition"] = 'attachment; filename="Synchroniser-AnnuaireZapram.ps1"'
    return reponse
