"""Écrans des problèmes : liste avec répétitions repérées, création, fiche, résolution groupée."""
from django.contrib import messages
from django.db.models import Count, Q, Sum
from django.shortcuts import get_object_or_404, redirect, render
from django.views.decorators.http import require_POST

from espace.views import ecran

from . import problemes as prb
from .forms import ProblemeForm, ResolutionProblemeForm, SuiviProblemeForm
from .models import Probleme, Ticket, duree_lisible, numero_de_probleme, numero_de_reference
from django.utils.translation import gettext as _, ngettext

P = Probleme.Statut


def _avec_compteurs(qs):
    return qs.select_related("categorie", "responsable").annotate(
        nb_incidents=Count("incidents", distinct=True),
        nb_ouverts=Count("incidents", filter=~Q(incidents__statut__in=Ticket.STATUTS_TERMINES), distinct=True),
        nb_clients=Count("incidents__client", distinct=True))


@ecran
def problemes(request):
    vues = {
        "ouverts": (_("En cours"), Probleme.objects.exclude(statut=P.RESOLU)),
        "erreurs": (_("Erreurs connues"), Probleme.objects.filter(statut=P.ERREUR_CONNUE)),
        "resolus": (_("Résolus"), Probleme.objects.filter(statut=P.RESOLU)),
        "tous": (_("Tous"), Probleme.objects.all()),
    }
    vue = request.GET.get("vue") if request.GET.get("vue") in vues else "ouverts"
    liste = _avec_compteurs(vues[vue][1]).order_by("-priorite", "-numero") if vue != "resolus" \
        else _avec_compteurs(vues[vue][1]).order_by("-resolu_le")
    return render(request, "support/problemes.html", {
        "liste": liste, "vue": vue, "onglets": [(k, nom, qs.count()) for k, (nom, qs) in vues.items()],
        "repetitions": prb.repetitions(), "seuil": prb.seuil(), "jours": prb.jours()})


def _candidats(request):
    ids = [int(x) for x in (request.POST.get("candidats") or request.GET.get("tickets") or "").split(",")
           if x.strip().isdigit()]
    return list(Ticket.objects.filter(pk__in=ids).select_related("client", "categorie").order_by("numero"))


@ecran
def probleme_nouveau(request):
    candidats = _candidats(request)
    initial = {"responsable": request.user, "tickets": [t.pk for t in candidats]}
    if candidats:
        initial["titre"] = candidats[0].sujet
        categories = {t.categorie_id for t in candidats}
        if len(categories) == 1 and None not in categories:
            initial["categorie"] = categories.pop()
        initial["symptome"] = "\n".join(f"{t.reference} ({t.client.nom if t.client_id else 'client à qualifier'}) : "
                                        f"{t.sujet}" for t in candidats)
    form = ProblemeForm(request.POST or None, initial=initial, candidats=candidats)
    if request.method == "POST" and form.is_valid():
        d = form.cleaned_data
        p = prb.creer(titre=d["titre"], auteur=request.user, tickets=d.get("tickets") or [],
                      symptome=d["symptome"], priorite=d["priorite"], categorie=d["categorie"],
                      responsable=d["responsable"])
        messages.success(request, (_("Problème %(reference)s créé") % {"reference": p.reference})
                         + ((ngettext(", %(n)s incident rattaché.", ", %(n)s incidents rattachés.", p.incidents.count())
                            % {"n": p.incidents.count()}) if p.incidents.exists() else "."))
        return redirect("probleme", numero=p.numero)
    return render(request, "support/probleme_formulaire.html", {
        "form": form, "candidats": ",".join(str(t.pk) for t in candidats)})


@ecran
def probleme(request, numero):
    p = get_object_or_404(Probleme.objects.select_related("categorie", "responsable", "cree_par"), numero=numero)
    if request.method == "POST":
        form = SuiviProblemeForm(request.POST, instance=p)
        if form.is_valid():
            avant = Probleme.objects.get(pk=p.pk).statut
            p = form.save()
            texte = _("Problème enregistré.")
            if p.statut == P.ERREUR_CONNUE and avant != P.ERREUR_CONNUE:
                texte = _("Problème enregistré : c'est maintenant une erreur connue.")
            messages.success(request, texte)
            return redirect("probleme", numero=numero)
    else:
        form = SuiviProblemeForm(instance=p)
    incidents = p.incidents.select_related("client", "demandeur", "assigne").order_by("-numero")
    temps = p.temps.select_related("intervenant")
    ouverts = [t for t in incidents if t.est_ouvert]
    return render(request, "support/probleme.html", {
        "p": p, "form": form, "incidents": incidents, "ouverts": ouverts,
        "nb_clients": len({t.client_id for t in incidents if t.client_id}),
        "temps": temps, "temps_total": duree_lisible(temps.aggregate(s=Sum("duree_min"))["s"] or 0),
        "resolution_form": ResolutionProblemeForm(initial={
            "resolution": p.resolution, "incidents": True, "message": prb.message_de_resolution(p)}),
        "suggestions": _suggestions_pour(p)})


def _suggestions_pour(p):
    """Incidents récents qui ressemblent au problème et n'y sont pas encore rattachés."""
    if not p.est_ouvert:
        return []
    mots = prb.mots(p.titre)
    return [t for t in prb.incidents_recents() if t.est_ouvert and (
        (p.categorie_id and t.categorie_id == p.categorie_id) or prb.se_ressemblent(mots, prb.mots(t.sujet)))][:8]


@ecran
@require_POST
def probleme_rattacher(request, numero):
    p = get_object_or_404(Probleme, numero=numero)
    tickets = []
    for ref in request.POST.getlist("reference"):
        n = numero_de_reference(ref)
        t = Ticket.objects.filter(numero=n).first() if n else None
        if t:
            tickets.append(t)
    if not tickets:
        messages.error(request, _("Ticket introuvable."))
    else:
        n = prb.rattacher(p, tickets, request.user)
        messages.success(request, (ngettext("%(n)s incident rattaché à %(reference)s.", "%(n)s incidents rattachés à %(reference)s.", n)
                                           % {"n": n, "reference": p.reference}) if n
                         else _("Déjà rattaché à ce problème."))
    return redirect("probleme", numero=numero)


@ecran
@require_POST
def probleme_detacher(request, numero, ticket):
    p = get_object_or_404(Probleme, numero=numero)
    t = get_object_or_404(Ticket, numero=ticket)
    if prb.detacher(p, t, request.user):
        messages.success(request, (_("%(reference)s détaché de %(reference2)s.") % {"reference": t.reference, "reference2": p.reference}))
    return redirect(request.POST.get("suivant") if request.POST.get("suivant", "").startswith("/support/")
                    else f"/support/problemes/{numero}/")


@ecran
@require_POST
def probleme_resoudre(request, numero):
    p = get_object_or_404(Probleme, numero=numero)
    form = ResolutionProblemeForm(request.POST)
    if not form.is_valid():
        messages.error(request, _("Décrivez la correction appliquée pour résoudre le problème."))
        return redirect("probleme", numero=numero)
    d = form.cleaned_data
    resolus = prb.resoudre(p, auteur=request.user, resolution=d["resolution"], resoudre_incidents=d["incidents"],
                           message=d["message"] if d["incidents"] else "")
    messages.success(request, f"{p.reference} résolu"
                     + ((ngettext(" avec %(n)s incident, client prévenu.", " avec %(n)s incidents, clients prévenus.", len(resolus))
                            % {"n": len(resolus)}) if resolus else "."))
    return redirect("probleme", numero=numero)


@ecran
@require_POST
def probleme_rouvrir(request, numero):
    p = get_object_or_404(Probleme, numero=numero)
    p.statut = P.ERREUR_CONNUE if p.cause.strip() else P.OUVERT
    p.save()
    messages.success(request, (_("%(reference)s rouvert.") % {"reference": p.reference}))
    return redirect("probleme", numero=numero)


@ecran
@require_POST
def ticket_probleme(request, numero):
    """Depuis la fiche ticket : rattacher à un problème existant (liste ou PRB-0003), ou détacher."""
    t = get_object_or_404(Ticket, numero=numero)
    if request.POST.get("action") == "detacher" and t.probleme_id:
        ref = t.probleme.reference
        prb.detacher(t.probleme, t, request.user)
        messages.success(request, (_("Ticket détaché de %(ref)s.") % {"ref": ref}))
        return redirect("ticket", numero=numero)
    n = numero_de_probleme(request.POST.get("probleme"))
    p = Probleme.objects.filter(numero=n).first() if n else None
    if not p:
        messages.error(request, _("Problème introuvable."))
    else:
        prb.rattacher(p, [t], request.user)
        messages.success(request, (_("Ticket rattaché au problème %(reference)s.") % {"reference": p.reference})
                         + (_(" Son contournement est disponible dans le panneau Problème.") if p.contournement else ""))
    return redirect("ticket", numero=numero)
