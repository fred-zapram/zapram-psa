"""Écrans des annexes d'un devis : pièces jointes et proposition commerciale."""
from django.contrib import messages
from django.core.exceptions import ValidationError
from django.http import FileResponse, Http404, HttpResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.views.decorators.http import require_POST

import fichiers
from commercial.models import Proposition
from documentation.rendu import html as md_html
from espace.views import ecran

from . import latex, services
from .forms import AjoutForm, PropositionCommercialeForm
from .modele import texte_initial
from .models import PieceJointeDevis, PropositionCommerciale
from django.utils.translation import gettext as _, ngettext


def _modifiable(devis):
    return devis.statut == Proposition.Statut.BROUILLON


def _refus(request, devis):
    messages.error(request, _("Ce devis n'est plus un brouillon : créez une nouvelle version pour changer ses annexes."))
    return redirect("proposition", pk=devis.pk)


def _retour(devis):
    return reverse("proposition", args=[devis.pk]) + "#annexes"


@ecran
@require_POST
def ajouter(request, pk):
    devis = get_object_or_404(Proposition, pk=pk)
    if not _modifiable(devis):
        return _refus(request, devis)
    form = AjoutForm(request.POST, request.FILES)
    if not form.is_valid():
        for erreurs in form.errors.values():
            messages.error(request, " ".join(erreurs))
        return redirect(_retour(devis))
    d = form.cleaned_data
    try:
        pieces = services.ajouter_fichiers(devis, d["fichiers"], d["origine"], request.user, d["lien"])
    except ValidationError as e:
        messages.error(request, " ".join(e.messages))
    except OSError:
        messages.error(request, _("%(serveur)s n'a pas accepté le fichier. Réessayez dans un instant.") % {"serveur": fichiers.nom_serveur().capitalize()})
    else:
        n = len(pieces)
        messages.success(request, (ngettext("%(n)s pièce jointe au devis.", "%(n)s pièces jointes au devis.", n) % {"n": n}))
    return redirect(_retour(devis))


@ecran
def telecharger(request, pk):
    pj = get_object_or_404(PieceJointeDevis, pk=pk)
    if not pj.fichier:
        raise Http404("Pas de fichier")
    try:
        fichier = pj.fichier.open("rb")
    except Exception as e:  # noqa: BLE001
        raise Http404("Fichier introuvable") from e
    en_ligne = pj.est_image or pj.est_pdf
    return FileResponse(fichier, as_attachment=not en_ligne, filename=pj.nom, content_type=pj.type_mime or None)


@ecran
@require_POST
def modifier(request, pk):
    pj = get_object_or_404(PieceJointeDevis.objects.select_related("devis"), pk=pk)
    devis = pj.devis
    if not _modifiable(devis):
        return _refus(request, devis)
    action = request.POST.get("action")
    if action == "supprimer":
        if pj.origine == PieceJointeDevis.Origine.PROPOSITION:
            PropositionCommerciale.objects.filter(pdf=pj).update(generee_le=None)
        pj.supprimer()
        messages.success(request, (_("« %(nom)s » retirée du devis.") % {"nom": pj.nom}))
    elif action in ("joindre_signature", "dans_proposition"):
        valeur = request.POST.get("valeur") == "1"
        if action == "dans_proposition" and not pj.est_image:
            valeur = False
        setattr(pj, action, valeur)
        pj.save(update_fields=[action])
        if pj.origine == PieceJointeDevis.Origine.PROPOSITION and action == "joindre_signature":
            PropositionCommerciale.objects.filter(pdf=pj).update(joindre_signature=valeur)
    elif action in ("monter", "descendre"):
        pieces = list(devis.pieces_jointes.all())
        i = pieces.index(pj)
        j = i - 1 if action == "monter" else i + 1
        if 0 <= j < len(pieces):
            pieces[i], pieces[j] = pieces[j], pieces[i]
            for n, p in enumerate(pieces, 1):
                if p.ordre != n:
                    p.ordre = n
                    p.save(update_fields=["ordre"])
    return redirect(_retour(devis))


# --- Proposition commerciale --------------------------------------------------

@ecran
def proposition_commerciale(request, pk):
    devis = get_object_or_404(Proposition.objects.select_related("opportunite__client"), pk=pk)
    pc = PropositionCommerciale.objects.filter(devis=devis).first()
    if request.method == "POST":
        if not _modifiable(devis):
            return _refus(request, devis)
        form = PropositionCommercialeForm(request.POST, instance=pc or PropositionCommerciale(devis=devis))
        if form.is_valid():
            pc = form.save()
            if "generer" in request.POST:
                return _generer(request, pc, finale=request.POST.get("finale") == "1")
            messages.success(request, _("Proposition commerciale enregistrée."))
            return redirect("annexes_proposition", pk=devis.pk)
    else:
        form = PropositionCommercialeForm(instance=pc, initial=None if pc else texte_initial(devis))
    apercu = []
    for nom in PropositionCommerciale.SECTIONS + ("support",):
        valeur = form[nom].value() or ""
        apercu.append((form[nom].label, md_html(valeur)))
    return render(request, "annexes/proposition_commerciale.html", {
        "devis": devis, "o": devis.opportunite, "pc": pc, "form": form, "apercu": apercu,
        "modifiable": _modifiable(devis), "compilateur": bool(latex.compilateur()),
        "images": services.images_de(devis),
    })


def _generer(request, pc, finale):
    try:
        services.generer_pdf(pc, finale=finale, utilisateur=request.user)
    except latex.ErreurCompilation as e:
        messages.error(request, f"{e} {e.journal[:600]}".strip())
        return redirect("annexes_proposition", pk=pc.devis_id)
    except OSError:
        messages.error(request, _("Le PDF est prêt mais %(serveur)s ne l'a pas accepté. Réessayez dans un instant.") % {"serveur": fichiers.nom_serveur()})
        return redirect("annexes_proposition", pk=pc.devis_id)
    messages.success(request, _("Proposition commerciale générée et jointe au devis.")
                     + ("" if finale else _(" Version intermédiaire : elle porte un filigrane.")))
    return redirect(_retour(pc.devis))


@ecran
@require_POST
def generer(request, pk):
    pc = get_object_or_404(PropositionCommerciale, devis_id=pk)
    if not _modifiable(pc.devis):
        return _refus(request, pc.devis)
    return _generer(request, pc, finale=request.POST.get("finale") == "1")


@ecran
def source(request, pk):
    pc = get_object_or_404(PropositionCommerciale.objects.select_related("devis"), devis_id=pk)
    reponse = HttpResponse(services.source_tex(pc, finale=request.GET.get("finale") == "1"),
                           content_type="application/x-tex; charset=utf-8")
    reponse["Content-Disposition"] = f'attachment; filename="{pc.devis.numero} - Proposition commerciale.tex"'
    return reponse


@ecran
@require_POST
def retirer(request, pk):
    pc = get_object_or_404(PropositionCommerciale, devis_id=pk)
    if not _modifiable(pc.devis):
        return _refus(request, pc.devis)
    if pc.pdf:
        pc.pdf.supprimer()
    pc.delete()
    messages.success(request, _("Proposition commerciale retirée du devis."))
    return redirect(_retour(pc.devis))
