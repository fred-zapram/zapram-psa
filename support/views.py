"""Écrans de travail du support : tickets, fiche ticket, base de connaissances, rapports."""
from datetime import timedelta

from django.contrib import messages
from django.core.paginator import Paginator
from django.db.models import Avg, Count, F, Q, Sum
from django.http import FileResponse, Http404, JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.views.decorators.http import require_POST

from chrono import services as chrono_services
from clients.models import Contact, Contrat
from espace.views import ecran
from integrations.panneaux import panneaux_ticket

from . import authentik, notifications, rendezvous, services
from .forms import (ArticleForm, NotePriveeForm, AssignationForm, CommercialForm, EscaladeForm, IntervenantForm, ProfilAgentForm, ProprietesForm, ReponseForm,
                    RetourNiveau1Form, TempsForm, TicketForm, equipe)
from .models import (AccesPortail, Article, InvitationPortail, Niveau, ProfilAgent, Categorie, PieceJointe, Priorite,
                     ReponseType, SaisieTemps, Ticket,
                     numero_de_reference,
                     arrondir_duree, consommation_forfait_minutes, duree_lisible, solde_forfait_minutes)
from django.utils.formats import date_format
from django.utils.translation import gettext as _

S = Ticket.Statut


def _vues(user, maintenant):
    ouverts = Ticket.objects.exclude(statut__in=Ticket.STATUTS_TERMINES)
    return {
        "a_traiter": (_("À traiter"), ouverts.exclude(statut__in=Ticket.STATUTS_EN_PAUSE)),
        "miens": (_("Les miens"), ouverts.filter(Q(assigne=user) | Q(intervenants=user)).distinct()),
        "niveau2": (_("Niveau 2"), ouverts.filter(niveau=Niveau.N2)),
        "attente": (_("En attente"), ouverts.filter(statut__in=Ticket.STATUTS_EN_PAUSE)),
        "retard": (_("En retard"), ouverts.filter(en_pause_depuis__isnull=True).filter(
            Q(resolution_due__lt=maintenant)
            | Q(premiere_reponse_le__isnull=True, premiere_reponse_due__lt=maintenant))),
        "qualifier": (_("À qualifier"), ouverts.filter(Q(client__isnull=True) | Q(assigne__isnull=True))),
        "resolus": (_("Résolus"), Ticket.objects.filter(statut__in=Ticket.STATUTS_TERMINES)),
        "tous": (_("Tous"), Ticket.objects.all()),
    }


@ecran
def tickets(request):
    maintenant = timezone.now()
    vues = _vues(request.user, maintenant)
    vue = request.GET.get("vue") if request.GET.get("vue") in vues else "a_traiter"
    q = request.GET.get("q", "").strip()
    priorite = request.GET.get("priorite", "")
    categorie = request.GET.get("categorie", "")
    agent = request.GET.get("agent", "")
    qs = vues[vue][1].select_related("client", "demandeur", "assigne", "categorie__parent", "probleme")
    if q:
        filtre = (Q(sujet__icontains=q) | Q(client__nom__icontains=q) | Q(demandeur__nom__icontains=q)
                  | Q(demandeur_email__icontains=q) | Q(etiquettes__icontains=q))
        num = numero_de_reference(q)
        if num:
            filtre |= Q(numero=num)
        qs = qs.filter(filtre)
    if priorite.isdigit():
        qs = qs.filter(priorite=int(priorite))
    if categorie.isdigit():
        qs = qs.filter(Q(categorie_id=categorie) | Q(categorie__parent_id=categorie))
    if agent == "aucun":
        qs = qs.filter(assigne__isnull=True)
    elif agent.isdigit():
        qs = qs.filter(Q(assigne_id=agent) | Q(intervenants=agent)).distinct()
    ordre = ["-priorite", F("resolution_due").asc(nulls_last=True)] if vue not in ("resolus", "tous") \
        else ["-numero"]
    page = Paginator(qs.order_by(*ordre), 40).get_page(request.GET.get("page"))
    for t in page:
        t.etat = t.etat_sla(maintenant)
    onglets = [(cle, nom, lot.count()) for cle, (nom, lot) in vues.items()]
    return render(request, "support/tickets.html", {
        "page": page, "onglets": onglets, "vue": vue, "q": q, "priorite": priorite, "categorie": categorie,
        "priorites": Priorite.choices, "categories": Categorie.objects.filter(parent__isnull=True),
        "agent": agent, "agents": equipe(),
        "reste": f"&vue={vue}&q={q}&priorite={priorite}&categorie={categorie}&agent={agent}"})


@ecran
def ticket_nouveau(request):
    initial = {"assigne": request.user, "canal": Ticket.Canal.TELEPHONE}
    if request.GET.get("client", "").isdigit():
        initial["client"] = int(request.GET["client"])
    form = TicketForm(request.POST or None, request.FILES or None, initial=initial)
    if request.method == "POST" and form.is_valid():
        d = form.cleaned_data
        champs = {k: d[k] for k in ("site", "canal", "type", "categorie", "priorite", "statut", "assigne",
                                    "etiquettes", "devis")}
        ticket = services.creer_ticket(sujet=d["sujet"], description=d["description"], client=d["client"],
                                       demandeur=d["demandeur"], auteur=request.user, fichiers=d["fichiers"],
                                       **champs)
        ticket.intervenants.set([u for u in d["intervenants"] if u.pk != ticket.assigne_id])
        messages.success(request, (_("Ticket %(reference)s créé.") % {"reference": ticket.reference}))
        return redirect("ticket", numero=ticket.numero)
    return render(request, "support/ticket_formulaire.html", {
        "form": form, "titre": _("Nouveau ticket"), "retour": "/support/"})


@ecran
def ticket_modifier(request, numero):
    ticket = get_object_or_404(Ticket, numero=numero)
    form = TicketForm(request.POST or None, instance=ticket)
    if request.method == "POST" and form.is_valid():
        t = form.save()
        if t.assigne_id:
            t.intervenants.remove(t.assigne)
        messages.success(request, _("Ticket enregistré."))
        return redirect("ticket", numero=numero)
    return render(request, "support/ticket_formulaire.html", {
        "form": form, "titre": (_("Modifier %(reference)s") % {"reference": ticket.reference}), "retour": f"/support/{numero}/", "ticket": ticket})


@ecran
def ticket(request, numero):
    t = get_object_or_404(Ticket.objects.select_related("client", "demandeur", "assigne", "site", "sla", "contrat",
                                                        "categorie__parent", "fusionne_dans", "probleme",
                                                        "devis__opportunite", "affaire__etape",
                                                        "affaire__responsable"), numero=numero)
    chrono = chrono_services.chrono_de(request.user, t)
    if request.method == "POST":
        form = ReponseForm(request.POST, request.FILES)
        if form.is_valid():
            d = form.cleaned_data
            interne = d["interne"] or "note" in request.POST
            temps_min = d["temps_min"] or 0
            # « Arrêter le chrono et compter » : la réponse emporte le temps du chrono, qui s'arrête.
            # Résoudre ou fermer le ticket l'arrête aussi : le travail est fini.
            termine = d["statut"] in (S.RESOLU, S.FERME)
            par_chrono = bool(chrono and (request.POST.get("chrono") or termine))
            if par_chrono:
                temps_min = chrono.minutes()
            services.repondre(t, texte=d["texte"], auteur=request.user, interne=interne,
                              statut=d["statut"] or None, fichiers=d["fichiers"], temps_min=temps_min,
                              mode=d["mode"])
            if par_chrono:
                chrono_services.abandonner(chrono)
            sans_texte = not (d["texte"] or "").strip() and not d["fichiers"]
            messages.success(request, (_("Ticket mis à jour") if sans_texte else
                                       _("Ajouté à la note privée") if interne else _("Réponse envoyée au client"))
                             + ((_(", chrono arrêté (%(duree_lisible)s décomptées).") % {"duree_lisible": duree_lisible(arrondir_duree(temps_min, d['mode'], t.contrat))})
                                if par_chrono else "."))
            return redirect("ticket", numero=numero)
    else:
        form = ReponseForm(initial={"statut": S.ATTENTE_CLIENT if t.statut != S.ATTENTE_TIERS else ""})
    fil = (t.messages.select_related("auteur", "auteur_contact").prefetch_related("pieces_jointes"))
    forfait = t.contrat if t.mode_facturation == "forfait" else (
        t.forfait_actif() if t.mode_facturation == "mensuel" and not t.contrat_id else None)
    saisies = t.saisies_temps.select_related("intervenant", "forfait", "facture", "ticket__contrat")
    reponses = [(r.titre, r.rendre(t)) for r in ReponseType.objects.filter(
        Q(categorie__isnull=True) | Q(categorie=t.categorie_id) | Q(categorie__parent=t.categorie_id)
        | Q(categorie=getattr(t.categorie, "parent_id", None)))]
    return render(request, "support/ticket.html", {
        "t": t, "fil": fil, "form": form, "proprietes": ProprietesForm(instance=t), "etat": t.etat_sla(),
        "reponses_types": reponses, "saisies": saisies, "temps_form": TempsForm(),
        "temps_total": duree_lisible(saisies.aggregate(s=Sum("duree_facturee_min"))["s"] or 0),
        "forfait": forfait, "forfait_solde": duree_lisible(solde_forfait_minutes(forfait)) if forfait else None,
        "forfait_reste": bool(forfait) and solde_forfait_minutes(forfait) > 0,
        "autres": (t.client.tickets.exclude(pk=t.pk).order_by("-numero")[:5] if t.client_id else []),
        "lies": t.lie_a.all(), "statuts": Ticket.Statut.choices, "chrono": chrono,
        **_contexte_probleme(t),
        "intervenants": [u for u in t.intervenants.all() if u.pk != t.assigne_id],
        "intervenant_form": IntervenantForm(ticket=t), "assignation_form": AssignationForm(initial={"assigne": t.assigne_id}), "escalade_form": EscaladeForm(ticket=t),
        "retour_form": RetourNiveau1Form(ticket=t),
        "commercial_form": CommercialForm(),
        "proposition_rdv": rendezvous.texte_proposition(t, request.user),
        **_contexte_note(t, request.user),
        "panneaux_integrations": panneaux_ticket(t, request)})


def _contexte_note(t, user):
    """Panneau « Note privée » : texte, version lue (contre l'écrasement), historique et insertions rapides."""
    note = services.note_privee(t)
    versions = list(note.versions.select_related("auteur")[:20]) if note else []
    demandeur = str(t.demandeur) if t.demandeur_id else ""
    return {"note": note, "note_versions": versions, "note_version": versions[0].pk if versions else 0,
            "note_signature": user.get_full_name() or user.get_username(), "note_demandeur": demandeur}


@ecran
@require_POST
def ticket_note_privee(request, numero):
    """Enregistre la note privée du ticket. Répond en JSON au panneau (enregistrement sans recharger la page)."""
    t = get_object_or_404(Ticket, numero=numero)
    en_json = request.headers.get("Accept", "").startswith("application/json")
    form = NotePriveeForm(request.POST)
    if not form.is_valid():
        if en_json:
            return JsonResponse({"erreur": " ".join(e for l in form.errors.values() for e in l)}, status=400)
        messages.error(request, _("La note privée n'a pas pu être enregistrée."))
        return redirect("ticket", numero=numero)
    d = form.cleaned_data
    try:
        note = services.enregistrer_note_privee(t, d["texte"], request.user, version_lue=d["version"])
    except services.NoteModifiee as e:
        qui = e.note.modifie_par.get_full_name() or e.note.modifie_par.get_username() if e.note.modifie_par else ""
        texte = (_("%(nom)s vient de modifier la note privée. Votre texte n'a pas été enregistré : "
                   "copiez-le, rechargez la page et ajoutez-le à la note à jour.") % {"nom": qui} if qui else
                 _("La note privée vient d'être modifiée. Votre texte n'a pas été enregistré : "
                   "copiez-le, rechargez la page et ajoutez-le à la note à jour."))
        if en_json:
            return JsonResponse({"erreur": texte, "conflit": True}, status=409)
        messages.error(request, texte)
        return redirect("ticket", numero=numero)
    version = note.versions.values_list("pk", flat=True).first() or 0
    if en_json:
        return JsonResponse({"version": version, "modifie_le": date_format(timezone.localtime(note.modifie_le),
                                                                          "SHORT_DATETIME_FORMAT")})
    messages.success(request, _("Note privée enregistrée."))
    return redirect("ticket", numero=numero)


def _contexte_probleme(t):
    """Panneau Problème de la fiche ticket : problème rattaché, ou répétitions repérées et problèmes proches."""
    from . import problemes as prb
    from .models import Probleme
    if t.probleme_id:
        return {"probleme": t.probleme}
    if t.type != Ticket.Type.INCIDENT or t.fusionne_dans_id:
        return {}
    ouverts = list(Probleme.objects.exclude(statut=Probleme.Statut.RESOLU).order_by("-numero")[:30])
    proches = prb.problemes_proches(t) if t.est_ouvert else []
    return {"repetitions": prb.repetitions_de(t) if t.est_ouvert else [], "problemes_proches": proches,
            "jours_problemes": prb.jours(),
            "problemes_ouverts": [p for p in ouverts if p not in proches]}


def _facturation_texte(t):
    if t.contrat_id:
        return f"{t.contrat.get_type_display()}{f' « {t.contrat.intitule} »' if t.contrat.intitule else ''}"
    return t.mode_facturation_texte.lower()


@ecran
@require_POST
def ticket_proprietes(request, numero):
    t = get_object_or_404(Ticket, numero=numero)
    avant = {f: getattr(t, f"get_{f}_display")() for f in ("statut", "priorite")}
    facturation_avant = _facturation_texte(t)
    form = ProprietesForm(request.POST, instance=t)
    if form.is_valid():
        t = form.save()
        changes = [f"{f} : {avant[f]} → {getattr(t, f'get_{f}_display')()}" for f in avant
                   if avant[f] != getattr(t, f"get_{f}_display")()]
        if _facturation_texte(t) != facturation_avant:
            changes.append((_("facturation : %(facturation_avant)s → %(facturation_texte)s") % {"facturation_avant": facturation_avant, "facturation_texte": _facturation_texte(t)}))
        if changes:
            services.evenement(t, _("Changement de %(champs)s.") % {"champs": ", ".join(changes)}, request.user)
        if t.statut == S.RESOLU and avant["statut"] != t.get_statut_display():
            from . import notifications
            notifications.resolution(t)
        arret = ""
        chrono = chrono_services.chrono_de(request.user, t)
        if chrono and t.statut in (S.RESOLU, S.FERME):
            # Ticket résolu ou fermé : le chrono s'arrête et son temps est compté (à distance).
            saisie = chrono_services.arreter(chrono)
            arret = (_(" Chrono arrêté : %(duree_texte)s décomptées.") % {"duree_texte": saisie.duree_texte})
        messages.success(request, _("Ticket mis à jour.") + arret)
    else:
        messages.error(request, _("Modification refusée : ") + "; ".join(
            f"{k} : {' '.join(v)}" for k, v in form.errors.items()))
    return redirect("ticket", numero=numero)


@ecran
@require_POST
def ticket_intervenants(request, numero):
    """Panneau Équipe : changer l'assigné, ajouter ou retirer un collègue."""
    t = get_object_or_404(Ticket, numero=numero)
    if request.POST.get("action") == "assigner":
        form = AssignationForm(request.POST)
        if form.is_valid():
            services.assigner(t, form.cleaned_data["assigne"], auteur=request.user)
            messages.success(request, (_("Ticket assigné à %(nom)s.") % {"nom": services.nom(t.assigne)}))
        return redirect("ticket", numero=numero)
    retirer = request.POST.get("retirer", "")
    if retirer.isdigit():
        u = t.intervenants.filter(pk=retirer).first()
        if u:
            t.intervenants.remove(u)
            services.evenement(t, (_("%(nom)s ne suit plus le ticket.") % {"nom": services.nom(u)}), request.user)
            messages.success(request, (_("%(nom)s ne suit plus le ticket.") % {"nom": services.nom(u)}))
        return redirect("ticket", numero=numero)
    form = IntervenantForm(request.POST, ticket=t)
    if form.is_valid():
        u = form.cleaned_data["intervenant"]
        t.intervenants.add(u)
        services.evenement(t, (_("%(nom)s rejoint le ticket.") % {"nom": services.nom(u)}), request.user)
        messages.success(request, (_("%(nom)s suit maintenant le ticket : réponse possible, et alerte à chaque message du client.") % {"nom": services.nom(u)}))
    else:
        messages.error(request, _("Choisissez un membre de l'équipe."))
    return redirect("ticket", numero=numero)


@ecran
@require_POST
def ticket_escalader(request, numero):
    t = get_object_or_404(Ticket, numero=numero)
    form = EscaladeForm(request.POST, ticket=t)
    if form.is_valid():
        vers = form.cleaned_data["vers"]
        services.escalader(t, vers=vers, motif=form.cleaned_data["motif"], auteur=request.user)
        messages.success(request, (_("%(reference)s escaladé au niveau 2 : %(nom)s a la main.") % {"reference": t.reference, "nom": services.nom(vers)}))
    else:
        messages.error(request, _("Escalade refusée : indiquez à qui transmettre et pourquoi."))
    return redirect("ticket", numero=numero)


@ecran
@require_POST
def ticket_commercial(request, numero):
    """Demande de changement hors contrat → affaire dans le pipeline, confiée à un commercial."""
    t = get_object_or_404(Ticket, numero=numero)
    form = CommercialForm(request.POST)
    if t.type != Ticket.Type.CHANGEMENT:
        messages.error(request, _("Seule une demande de changement passe au commercial."))
    elif not t.client_id:
        messages.error(request, _("Choisissez d'abord le client du ticket."))
    elif form.is_valid():
        affaire = services.confier_au_commercial(t, note=form.cleaned_data["note"], auteur=request.user)
        messages.success(request, (_("Affaire « %(intitule)s » ouverte dans le pipeline") % {"intitule": affaire.intitule})
                         + (f" pour {services.nom(affaire.responsable)}" if affaire.responsable
                            else _(", commercial à choisir sur sa fiche"))
                         + ". Le client est prévenu et le ticket fermé.")
    else:
        messages.error(request, _("Note trop longue."))
    return redirect("ticket", numero=numero)


@ecran
@require_POST
def ticket_niveau1(request, numero):
    t = get_object_or_404(Ticket, numero=numero)
    form = RetourNiveau1Form(request.POST, ticket=t)
    if form.is_valid():
        services.rendre_niveau_1(t, vers=form.cleaned_data["vers"], auteur=request.user)
        messages.success(request, (_("%(reference)s rendu au niveau 1.") % {"reference": t.reference}))
    return redirect("ticket", numero=numero)


@ecran
@require_POST
def ticket_temps(request, numero):
    t = get_object_or_404(Ticket, numero=numero)
    form = TempsForm(request.POST)
    if form.is_valid():
        saisie = form.save(commit=False)
        saisie.ticket, saisie.intervenant = t, request.user
        saisie.save()
        messages.success(request, f"{saisie.duree_texte} décomptées"
                         + ((_(" sur le forfait « %(forfait)s ».") % {"forfait": saisie.forfait}) if saisie.forfait else "."))
    else:
        messages.error(request, _("Durée invalide."))
    return redirect("ticket", numero=numero)


@ecran
@require_POST
def temps_supprimer(request, pk):
    saisie = get_object_or_404(SaisieTemps, pk=pk)
    numero = saisie.ticket.numero
    saisie.delete()
    messages.success(request, _("Saisie supprimée."))
    return redirect("ticket", numero=numero)


@ecran
@require_POST
def ticket_lier(request, numero):
    t = get_object_or_404(Ticket, numero=numero)
    ref = numero_de_reference(request.POST.get("reference"))
    autre = Ticket.objects.filter(numero=ref).first() if ref else None
    if not autre or autre.pk == t.pk:
        messages.error(request, _("Ticket introuvable."))
        return redirect("ticket", numero=numero)
    if request.POST.get("action") == "fusionner":
        principal, doublon = (t, autre) if t.numero < autre.numero else (autre, t)
        services.fusionner(principal, [doublon], request.user)
        messages.success(request, (_("%(reference)s fusionné dans %(reference2)s.") % {"reference": doublon.reference, "reference2": principal.reference}))
        return redirect("ticket", numero=principal.numero)
    t.lie_a.add(autre)
    messages.success(request, (_("Lié à %(reference)s.") % {"reference": autre.reference}))
    return redirect("ticket", numero=numero)


@ecran
def piece_jointe(request, pk):
    pj = get_object_or_404(PieceJointe, pk=pk)
    return _servir(pj)


def _servir(pj):
    try:
        fichier = pj.fichier.open("rb")
    except Exception as e:  # noqa: BLE001
        raise Http404("Fichier introuvable") from e
    return FileResponse(fichier, as_attachment=not (pj.type_mime or "").startswith("image/"), filename=pj.nom,
                        content_type=pj.type_mime or None)


# --- Base de connaissances ----------------------------------------------------

@ecran
def articles(request):
    q = request.GET.get("q", "").strip()
    qs = Article.objects.select_related("rubrique")
    if q:
        qs = qs.filter(Q(titre__icontains=q) | Q(contenu__icontains=q) | Q(mots_cles__icontains=q))
    return render(request, "support/articles.html", {"articles": qs, "q": q})


@ecran
def article_formulaire(request, pk=None):
    article = get_object_or_404(Article, pk=pk) if pk else None
    form = ArticleForm(request.POST or None, instance=article)
    if request.method == "POST":
        if article and request.POST.get("supprimer"):
            article.delete()
            messages.success(request, _("Article supprimé."))
            return redirect("articles")
        if form.is_valid():
            form.save()
            messages.success(request, _("Article enregistré."))
            return redirect("articles")
    return render(request, "espace/formulaire.html", {
        "form": form, "titre": article.titre if article else _("Nouvel article"), "retour": "/support/aide/",
        "fil": [(_("Support"), "/support/"), (_("Base de connaissances"), "/support/aide/")], "supprimable": bool(article),
        "aide": _("Les articles publiés et visibles des clients apparaissent sur le portail, et sont suggérés "
                "quand un client décrit un problème proche de leurs mots-clés.")})


# --- Rapports ----------------------------------------------------------------

@ecran
def rapports(request):
    maintenant = timezone.now()
    jours = int(request.GET.get("jours", 30)) if request.GET.get("jours", "30").isdigit() else 30
    depuis = maintenant - timedelta(days=jours)
    crees = Ticket.objects.filter(cree_le__gte=depuis)
    resolus = Ticket.objects.filter(resolu_le__gte=depuis)
    ouverts = Ticket.objects.exclude(statut__in=Ticket.STATUTS_TERMINES)

    respect = [t for t in resolus.filter(resolution_due__isnull=False) if t.resolu_le <= t.resolution_due]
    nb_sla = resolus.filter(resolution_due__isnull=False).count()
    reponses = [t for t in Ticket.objects.filter(premiere_reponse_le__gte=depuis, premiere_reponse_due__isnull=False)]
    rep_ok = [t for t in reponses if t.premiere_reponse_le <= t.premiere_reponse_due]
    delais = [(t.premiere_reponse_le - t.cree_le).total_seconds() / 3600 for t in reponses]
    satisf = resolus.filter(satisfaction__isnull=False)

    temps = (SaisieTemps.objects.filter(date__gte=timezone.localdate() - timedelta(days=jours))
             .values("ticket__client__nom", "ticket__client_id")
             .annotate(minutes=Sum("duree_facturee_min"), deplacements=Sum("frais_deplacement"),
                       tickets=Count("ticket", distinct=True))
             .order_by("-minutes")[:15])
    for ligne in temps:
        ligne["duree"] = duree_lisible(ligne["minutes"] or 0)

    aujourdhui = timezone.localdate()
    forfaits = []
    for f in Contrat.objects.filter(type=Contrat.Type.HEURES).filter(
            Q(fin__isnull=True) | Q(fin__gte=aujourdhui - timedelta(days=30))).select_related("client"):
        total = int(f.heures_incluses * 60)
        solde = solde_forfait_minutes(f)
        expire = f.fin and f.fin < aujourdhui
        alerte = expire or solde <= total * 0.2 or (f.fin and (f.fin - aujourdhui).days <= 30)
        forfaits.append({"f": f, "solde": duree_lisible(solde), "conso": duree_lisible(consommation_forfait_minutes(f)),
                         "pct": min(100, int(100 * (total - solde) / total)) if total else 100,
                         "alerte": alerte, "expire": expire})
    forfaits.sort(key=lambda x: (not x["alerte"], x["f"].fin or aujourdhui))

    par_categorie = (crees.values("categorie__nom", "categorie__parent__nom").annotate(n=Count("id")).order_by("-n")[:8])
    par_canal = [(Ticket.Canal(c["canal"]).label, c["n"]) for c in
                 crees.values("canal").annotate(n=Count("id")).order_by("-n")]
    pic = max([c["n"] for c in par_categorie] + [1])
    return render(request, "support/rapports.html", {
        "jours": jours, "crees": crees.count(), "resolus": resolus.count(), "ouverts": ouverts.count(),
        "en_retard": sum(1 for t in ouverts if t.etat_sla(maintenant) == "depasse"),
        "taux_sla": round(100 * len(respect) / nb_sla) if nb_sla else None,
        "taux_reponse": round(100 * len(rep_ok) / len(reponses)) if reponses else None,
        "delai_reponse": round(sum(delais) / len(delais), 1) if delais else None,
        "satisfaction": satisf.aggregate(m=Avg("satisfaction"))["m"], "satisfaction_nb": satisf.count(),
        "satisfaction_detail": [(lib, satisf.filter(satisfaction=v).count()) for v, lib in Ticket.Satisfaction.choices],
        "temps": temps, "forfaits": forfaits, "par_canal": par_canal,
        "par_categorie": [{"nom": (f"{c['categorie__parent__nom']} › " if c["categorie__parent__nom"] else "")
                           + (c["categorie__nom"] or _("Sans catégorie")), "n": c["n"],
                           "largeur": int(100 * c["n"] / pic)} for c in par_categorie],
        "statuts": [(lib, ouverts.filter(statut=v).count(), v) for v, lib in Ticket.Statut.choices
                    if v not in Ticket.STATUTS_TERMINES],
    })



def inviter_au_portail(contact, manager, auteur):
    """Compte Authentik, groupe et mail d'invitation. Renvoie None si tout est parti, sinon l'erreur."""
    if not contact.email:
        return (_("%(contact)s n'a pas d'adresse mail.") % {"contact": contact})
    if Contact.objects.filter(email__iexact=contact.email).count() > 1:
        return _("Plusieurs contacts portent cette adresse : le portail ne saurait pas lequel relier.")
    try:
        compte, lien = authentik.inviter(contact)
    except authentik.ErreurAuthentik as e:
        return str(e)
    if not notifications.invitation_portail(contact, lien):
        return _("Le compte est créé mais le mail n'est pas parti. Réessayez.")
    InvitationPortail.objects.update_or_create(contact=contact, defaults={
        "compte_authentik": compte, "envoyee_le": timezone.now(), "envoyee_par": auteur,
        "manager": manager})
    return None


@ecran
@require_POST
def contact_inviter(request, pk):
    """Ouvre le portail à un contact : compte Authentik, groupe, mail avec le lien de mot de passe."""
    contact = get_object_or_404(Contact, pk=pk)
    suivant = request.POST.get("suivant") or ""
    retour = suivant if suivant.startswith("/") and not suivant.startswith("//") else "clients"
    erreur = inviter_au_portail(contact, request.POST.get("manager") == "1", request.user)
    if erreur:
        messages.error(request, erreur)
    else:
        messages.success(request, (_("Invitation au portail envoyée à %(email)s.") % {"email": contact.email}))
    return redirect(retour)


@ecran
@require_POST
def contact_portail(request, pk):
    """Rôle (utilisateur ou manager) et ouverture de l'accès au portail d'un contact."""
    contact = get_object_or_404(Contact, pk=pk)
    suivant = request.POST.get("suivant") or ""
    retour = suivant if suivant.startswith("/") and not suivant.startswith("//") else "clients"
    action = request.POST.get("action")
    acces = AccesPortail.objects.filter(contact=contact)
    if action in ("manager", "utilisateur"):
        manager = action == "manager"
        acces.update(voit_tout_le_client=manager)
        InvitationPortail.objects.filter(contact=contact).update(manager=manager)
        messages.success(request, (_("%(contact)s est maintenant %(valeur)s sur le portail.") % {"contact": contact, "valeur": 'manager' if manager else 'utilisateur'}))
    elif action in ("couper", "rouvrir"):
        acces.update(actif=action == "rouvrir")
        messages.success(request, (_("Accès au portail %(valeur)s pour %(contact)s.") % {"valeur": 'rouvert' if action == 'rouvrir' else 'coupé', "contact": contact}))
    return redirect(retour)


@ecran
def mon_agenda(request):
    """Page de réservation de 15 min de l'agent, proposée dans ses réponses aux tickets."""
    from django.conf import settings
    profil = ProfilAgent.objects.filter(utilisateur=request.user).first() or ProfilAgent(utilisateur=request.user)
    form = ProfilAgentForm(request.POST or None, instance=profil)
    suivant = request.POST.get("suivant") or request.GET.get("suivant") or ""
    suivant = suivant if suivant.startswith("/support/") else ""
    if request.method == "POST" and form.is_valid():
        form.save()
        messages.success(request, _("Votre profil support est enregistré."))
        return redirect(suivant or "mon_agenda")
    return render(request, "support/mon_agenda.html", {
        "form": form, "base": (settings.CALDIY_URL or "").rstrip("/"), "suivant": suivant})
