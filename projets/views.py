"""Écrans des projets, de leurs tâches et des modèles de tâches."""
import json

from django.contrib import messages
from django.db import transaction
from django.db.models import Max, Prefetch, Q
from django.http import JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.views.decorators.http import require_POST

from espace.views import ecran, suivant

from .forms import (ModeleProjetForm, ModeleTachesFormSet, ProjetForm, SaisieTempsForm, TacheForm,
                    TacheRapideForm)
from .models import ModeleProjet, Projet, SaisieTempsTache, Tache, duree_lisible
from django.utils.translation import gettext as _, ngettext

OUVERTS = [Projet.Statut.A_DEMARRER, Projet.Statut.EN_COURS, Projet.Statut.EN_PAUSE]


def etapes_connues():
    from .models import ModeleTache
    vues = set(Tache.objects.exclude(etape="").values_list("etape", flat=True).distinct()[:100])
    vues |= set(ModeleTache.objects.exclude(etape="").values_list("etape", flat=True).distinct()[:100])
    return sorted(vues | {_("Préparation"), _("Installation"), _("Configuration"), _("Recette"), _("Formation")})


# --- Projets -------------------------------------------------------------------

@ecran
def liste(request):
    filtre = request.GET.get("filtre", "ouverts")
    base = (Projet.objects.select_related("client", "bon_commande", "responsable")
            .prefetch_related("taches"))
    aujourdhui = timezone.localdate()
    filtres = {
        "ouverts": base.filter(statut__in=OUVERTS),
        "miens": base.filter(statut__in=OUVERTS).filter(Q(responsable=request.user) | Q(taches__assigne=request.user)).distinct(),
        "retard": base.filter(statut__in=OUVERTS, date_fin_prevue__lt=aujourdhui),
        "termines": base.filter(statut=Projet.Statut.TERMINE),
        "tous": base,
    }
    noms = {"ouverts": _("En cours"), "miens": _("Les miens"), "retard": _("En retard"), "termines": _("Terminés"), "tous": _("Tous")}
    onglets = [(k, noms[k], q.count()) for k, q in filtres.items()]
    return render(request, "projets/liste.html", {
        "projets": filtres.get(filtre, filtres["ouverts"]), "onglets": onglets, "filtre": filtre})


@ecran
def nouveau(request):
    from clients.models import Client
    from commandes.models import BonCommande
    initial = {"responsable": request.user, "date_debut": timezone.localdate()}
    bc = None
    if request.GET.get("bc"):
        bc = get_object_or_404(BonCommande, pk=request.GET["bc"])
        initial.update(client=bc.client, bon_commande=bc, nom=bc.objet or f"Projet {bc.numero}",
                       responsable=bc.responsable or request.user)
    elif request.GET.get("client"):
        initial["client"] = get_object_or_404(Client, pk=request.GET["client"])
    form = ProjetForm(request.POST or None, initial=initial)
    if request.method == "POST" and form.is_valid():
        with transaction.atomic():
            projet = form.save()
            n = 0
            if form.cleaned_data.get("importer_lignes"):
                n += len(projet.importer_lignes_bc())
            for modele in form.cleaned_data.get("modeles") or ():
                n += len(modele.appliquer(projet))
        messages.success(request, ((ngettext("Projet %(numero)s créé avec %(n)s tâche.", "Projet %(numero)s créé avec %(n)s tâches.", n) if n else _("Projet %(numero)s créé.")) % {"numero": projet.numero, "n": n}))
        return redirect("projet", pk=projet.pk)
    return render(request, "projets/formulaire.html", {"form": form, "bc": bc})


@ecran
def fiche(request, pk):
    projet = get_object_or_404(Projet.objects.select_related("client", "bon_commande", "responsable"), pk=pk)
    taches = list(projet.taches.select_related("assigne").prefetch_related("saisies_temps"))
    vue = request.GET.get("vue") or request.COOKIES.get("projet_vue") or "tableau"
    colonnes = [{"statut": s, "nom": Tache.Statut(s).label, "taches": [t for t in taches if t.statut == s]}
                for s in Tache.COLONNES]
    etapes = []
    for t in taches:
        if t.etape not in [e["nom"] for e in etapes]:
            etapes.append({"nom": t.etape, "taches": []})
        next(e for e in etapes if e["nom"] == t.etape)["taches"].append(t)
    temps = projet.temps_passe_min
    reponse = render(request, "projets/fiche.html", {
        "projet": projet, "taches": taches, "colonnes": colonnes, "etapes": etapes, "vue": vue,
        "form_tache": TacheRapideForm(), "etapes_connues": etapes_connues(),
        "modeles": ModeleProjet.objects.filter(actif=True).prefetch_related("taches"),
        "temps": temps, "temps_texte": duree_lisible(temps),
        "estimation_texte": duree_lisible(projet.estimation_min) if projet.estimation_min else "",
        "depassement": bool(projet.estimation_min and temps > projet.estimation_min),
        "saisies": SaisieTempsTache.objects.filter(tache__projet=projet).select_related("tache", "intervenant")[:15],
        "annulees": sum(1 for t in taches if t.statut == Tache.Statut.ANNULEE),
    })
    if request.GET.get("vue") in ("tableau", "liste"):
        reponse.set_cookie("projet_vue", request.GET["vue"], max_age=3600 * 24 * 365, samesite="Lax")
    return reponse


@ecran
def modifier(request, pk):
    projet = get_object_or_404(Projet, pk=pk)
    form = ProjetForm(request.POST or None, instance=projet)
    if request.method == "POST" and form.is_valid():
        form.save()
        messages.success(request, _("Projet enregistré."))
        return redirect("projet", pk=pk)
    return render(request, "projets/formulaire.html", {"form": form, "projet": projet})


@ecran
@require_POST
def changer_statut(request, pk):
    projet = get_object_or_404(Projet, pk=pk)
    statut = request.POST.get("statut")
    if statut not in Projet.Statut.values or statut == projet.statut:
        return redirect("projet", pk=pk)
    if statut == Projet.Statut.TERMINE:
        restantes = projet.taches.filter(statut__in=[Tache.Statut.A_FAIRE, Tache.Statut.EN_COURS,
                                                     Tache.Statut.EN_ATTENTE]).count()
        if restantes and not request.POST.get("forcer"):
            messages.error(request, (ngettext("Il reste %(restantes)s tâche ouverte. La terminer ou l'annuler d'abord.", "Il reste %(restantes)s tâches ouvertes. Les terminer ou les annuler d'abord.", restantes) % {"restantes": restantes}))
            return redirect("projet", pk=pk)
    projet.changer_statut(statut)
    messages.success(request, (_("Projet %(numero)s : %(statut)s.") % {"numero": projet.numero, "statut": projet.get_statut_display().lower()}))
    return redirect("projet", pk=pk)


@ecran
@require_POST
def appliquer_modele(request, pk):
    projet = get_object_or_404(Projet, pk=pk)
    modele = get_object_or_404(ModeleProjet, pk=request.POST.get("modele"), actif=True)
    creees = modele.appliquer(projet)
    messages.success(request, (ngettext("%(len)s tâche ajoutée depuis « %(nom)s ».", "%(len)s tâches ajoutées depuis « %(nom)s ».", len(creees)) % {"len": len(creees), "nom": modele.nom}))
    return redirect("projet", pk=pk)


@ecran
@require_POST
def importer_lignes(request, pk):
    projet = get_object_or_404(Projet, pk=pk)
    deja = set(projet.taches.exclude(ligne_bc=None).values_list("ligne_bc_id", flat=True))
    creees = projet.importer_lignes_bc()
    doublons = [t for t in creees if t.ligne_bc_id in deja]
    for t in doublons:
        t.delete()
    n = len(creees) - len(doublons)
    messages.success(request, (ngettext("%(n)s tâche reprise du bon de commande.", "%(n)s tâches reprises du bon de commande.", n) % {"n": n}) if n
                     else _("Toutes les lignes du bon de commande ont déjà leur tâche."))
    return redirect("projet", pk=pk)


# --- Tâches --------------------------------------------------------------------

@ecran
@require_POST
def tache_ajouter(request, pk):
    projet = get_object_or_404(Projet, pk=pk)
    form = TacheRapideForm(request.POST)
    if form.is_valid():
        tache = form.save(commit=False)
        tache.projet = projet
        tache.ordre = (projet.taches.aggregate(m=Max("ordre"))["m"] or 0) + 1
        tache.save()
    else:
        messages.error(request, _("Tâche non ajoutée : ") + " ".join(e for l in form.errors.values() for e in l))
    return redirect(suivant(request, f"/projets/{pk}/"))


@ecran
def tache(request, pk):
    t = get_object_or_404(Tache.objects.select_related("projet__client", "assigne", "ligne_bc"), pk=pk)
    form = TacheForm(request.POST or None, instance=t, prefix="tache")
    if request.method == "POST" and form.is_valid():
        form.save()
        messages.success(request, _("Tâche enregistrée."))
        return redirect(suivant(request, f"/projets/{t.projet_id}/"))
    saisies = t.saisies_temps.select_related("intervenant")
    return render(request, "projets/tache.html", {
        "tache": t, "projet": t.projet, "form": form, "etapes_connues": etapes_connues(),
        "form_temps": SaisieTempsForm(initial={"date": timezone.localdate()}, prefix="temps"),
        "saisies": saisies, "temps_texte": duree_lisible(t.temps_passe_min)})


@ecran
@require_POST
def tache_statut(request, pk):
    """Glisser-déposer du tableau, ou case à cocher de la vue liste."""
    t = get_object_or_404(Tache, pk=pk)
    statut = request.POST.get("etape") or request.POST.get("statut")
    if statut in Tache.Statut.values and statut != t.statut:
        t.statut = statut
        t.save(update_fields=["statut"])
    ordre = request.POST.get("ordre")
    if ordre:
        try:
            ids = [int(i) for i in json.loads(ordre)]
        except (ValueError, TypeError):
            ids = []
        for position, ident in enumerate(ids):
            Tache.objects.filter(pk=ident, projet_id=t.projet_id).update(ordre=position)
    if request.headers.get("x-requested-with") == "fetch":
        return JsonResponse({"ok": True})
    return redirect(suivant(request, f"/projets/{t.projet_id}/"))


@ecran
@require_POST
def tache_supprimer(request, pk):
    t = get_object_or_404(Tache, pk=pk)
    projet_id = t.projet_id
    if t.saisies_temps.exists():
        t.statut = Tache.Statut.ANNULEE
        t.save(update_fields=["statut"])
        messages.success(request, _("Du temps est saisi sur cette tâche : elle est annulée, pas supprimée."))
    else:
        t.delete()
        messages.success(request, _("Tâche supprimée."))
    return redirect("projet", pk=projet_id)


@ecran
@require_POST
def temps_ajouter(request, pk):
    t = get_object_or_404(Tache, pk=pk)
    form = SaisieTempsForm(request.POST, prefix="temps")
    if form.is_valid():
        saisie = form.save(commit=False)
        saisie.tache = t
        saisie.intervenant = request.user
        saisie.save()
        if t.statut == Tache.Statut.A_FAIRE:
            t.statut = Tache.Statut.EN_COURS
            t.save(update_fields=["statut"])
        messages.success(request, (_("%(duree_texte)s ajoutées sur « %(titre)s ».") % {"duree_texte": saisie.duree_texte, "titre": t.titre}))
    else:
        messages.error(request, _("Temps non enregistré : ") + " ".join(e for l in form.errors.values() for e in l))
    return redirect(suivant(request, f"/projets/taches/{pk}/"))


@ecran
@require_POST
def temps_supprimer(request, pk):
    s = get_object_or_404(SaisieTempsTache, pk=pk)
    tache_id = s.tache_id
    s.delete()
    messages.success(request, _("Saisie de temps supprimée."))
    return redirect(suivant(request, f"/projets/taches/{tache_id}/"))


@ecran
def mes_taches(request):
    aujourdhui = timezone.localdate()
    taches = (Tache.objects.filter(assigne=request.user, projet__statut__in=OUVERTS)
              .exclude(statut__in=[Tache.Statut.FAITE, Tache.Statut.ANNULEE])
              .select_related("projet__client").order_by("echeance", "projet_id", "ordre"))
    groupes = {"En retard": [], "Aujourd'hui": [], "Cette semaine": [], "Plus tard": [], "Sans échéance": []}
    for t in taches:
        if not t.echeance:
            groupes["Sans échéance"].append(t)
        elif t.echeance < aujourdhui:
            groupes["En retard"].append(t)
        elif t.echeance == aujourdhui:
            groupes["Aujourd'hui"].append(t)
        elif (t.echeance - aujourdhui).days <= 7:
            groupes["Cette semaine"].append(t)
        else:
            groupes["Plus tard"].append(t)
    return render(request, "projets/mes_taches.html", {
        "groupes": [(k, v) for k, v in groupes.items() if v], "nombre": len(taches)})


# --- Modèles de tâches ------------------------------------------------------------

@ecran
def modeles(request):
    return render(request, "projets/modeles.html", {
        "modeles": ModeleProjet.objects.prefetch_related(Prefetch("taches"))})


@ecran
def modele(request, pk=None):
    instance = get_object_or_404(ModeleProjet, pk=pk) if pk else ModeleProjet()
    form = ModeleProjetForm(request.POST or None, instance=instance)
    taches = ModeleTachesFormSet(request.POST or None, instance=instance, prefix="taches")
    if request.method == "POST" and form.is_valid() and taches.is_valid():
        with transaction.atomic():
            m = form.save()
            taches.instance = m
            taches.save()
        messages.success(request, (_("Modèle « %(nom)s » enregistré.") % {"nom": m.nom}))
        if "continuer" in request.POST:
            return redirect("projets_modele", pk=m.pk)
        return redirect("projets_modeles")
    return render(request, "projets/modele.html", {
        "form": form, "taches": taches, "modele": instance, "etapes_connues": etapes_connues()})
