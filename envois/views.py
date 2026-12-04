"""Écrans « Envoyer par e-mail » du devis (/propositions/) et de la facture (/facturation/), module Commercial."""
from django.contrib import messages
from django.core.exceptions import ValidationError
from django.shortcuts import get_object_or_404, redirect, render

from commercial.models import Proposition
from espace.views import ecran
from facturation.models import Facture

from . import services
from .forms import EnvoiDevisForm, EnvoiForm
from .models import Envoi
from django.utils.translation import gettext as _


def _erreur(e):
    return " ".join(e.messages) if isinstance(e, ValidationError) else str(e)


def _initial(destinataire, objet, corps):
    return {"a": destinataire, "objet": objet, "message": corps}


@ecran
def devis(request, pk):
    prop = get_object_or_404(Proposition.objects.select_related("opportunite__client", "opportunite__contact"),
                             pk=pk)
    if not prop.lignes.exists():
        messages.error(request, _("Ajouter au moins une ligne avant d'envoyer le devis."))
        return redirect("proposition", pk=pk)
    objet, corps = services.message_devis(prop, request.user)
    form = EnvoiDevisForm(request.POST or None,
                          initial=_initial(services.destinataire(prop)[1], objet, corps))
    if request.method == "POST" and form.is_valid():
        d = form.cleaned_data
        try:
            pieces = services.pieces_devis(prop, avec_annexes=d["annexes"])
            trace = services.envoyer(genre=Envoi.Genre.DEVIS, client=prop.opportunite.client, a=d["a"],
                                     copie=d["copie"], objet=d["objet"], corps=d["message"], pieces=pieces,
                                     user=request.user, proposition=prop)
        except ValidationError as e:
            messages.error(request, _erreur(e))
        else:
            brouillon = prop.statut == Proposition.Statut.BROUILLON
            services.apres_envoi_devis(prop, trace, request.user)
            messages.success(request, (_("Devis %(numero)s envoyé à %(destinataires)s.") % {"numero": prop.numero, "destinataires": trace.destinataires})
                             + (_(" Il passe « envoyé », relance programmée.") if brouillon else ""))
            return redirect("proposition", pk=pk)
    return render(request, "envois/formulaire.html", {
        "form": form, "genre": "devis", "titre": (_("Envoyer le devis %(numero)s") % {"numero": prop.numero}),
        "prop": prop, "client": prop.opportunite.client, "reglage": services.etat_reglage(),
        "pieces": [(_("Devis %(numero)s v%(version)s.pdf") % {"numero": prop.numero, "version": prop.version})],
        "brouillon": prop.statut == Proposition.Statut.BROUILLON,
        "envois": prop.envois.all()[:10]})


@ecran
def facture(request, pk):
    f = get_object_or_404(Facture.objects.select_related("echeancier__proposition__opportunite__client",
                                                         "client", "facture_origine"), pk=pk)
    raison = services.raison_facture_non_envoyable(f)
    if raison:
        messages.error(request, raison)
        return redirect("facture", pk=pk)
    objet, corps = services.message_facture(f, request.user)
    form = EnvoiForm(request.POST or None,
                     initial=_initial(services.destinataire_facture(f)[1], objet, corps))
    if request.method == "POST" and form.is_valid():
        d = form.cleaned_data
        try:
            pieces = services.pieces_facture(f)
            trace = services.envoyer(genre=Envoi.Genre.FACTURE, client=f.client, a=d["a"], copie=d["copie"],
                                     objet=d["objet"], corps=d["message"], pieces=pieces, user=request.user,
                                     facture=f)
        except ValidationError as e:
            messages.error(request, _erreur(e))
        else:
            services.apres_envoi_facture(f, trace, request.user)
            messages.success(request, ((_("Avoir n° %(numero)s envoyé à %(destinataires)s.") if f.est_avoir
                               else _("Facture n° %(numero)s envoyée à %(destinataires)s."))
                              % {"numero": f.numero, "destinataires": trace.destinataires}))
            return redirect("facture", pk=pk)
    nom = _("l'avoir") if f.est_avoir else _("la facture")
    return render(request, "envois/formulaire.html", {
        "form": form, "genre": "facture", "titre": (_("Envoyer %(nom)s n° %(numero)s") % {"nom": nom, "numero": f.numero}), "f": f,
        "client": f.client, "reglage": services.etat_reglage(),
        "pieces": [f"{'Avoir' if f.est_avoir else 'Facture'} {f.numero}.pdf"],
        "envois": f.envois.all()[:10]})
