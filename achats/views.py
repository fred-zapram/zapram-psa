"""Écrans des achats et du stock (option « achats_stock »)."""
from decimal import Decimal, InvalidOperation
from functools import wraps

from django.contrib import messages
from django.core.exceptions import ValidationError
from django.core.paginator import Paginator
from django.db import transaction
from django.db.models import DecimalField, OuterRef, Q, Subquery, Sum, Value
from django.db.models.functions import Coalesce
from django.http import Http404
from django.shortcuts import get_object_or_404, redirect, render
from django.views.decorators.http import require_POST

from catalogue.models import Article
from commandes.models import BonCommande, LigneBonCommande
from droits.modules import option_active
from espace.views import ecran

from .forms import (AjustementForm, BonLivraisonForm, CommandeFournisseurForm, EntrepotForm, FournisseurForm,
                    LignesBLFormSet, LignesCFFormSet, ReglageStockForm, TarifsFormSet, TransfertForm)
from .models import (BonLivraison, CommandeFournisseur, Entrepot, Fournisseur, MouvementStock, NumeroSerie,
                     ReglageStock, ajuster, cout_moyen, lire_series, quantite_en_stock, receptionner,
                     transferer)

OPTION = "achats_stock"


def achats(vue):
    """Écran de l'équipe, présent seulement si l'option d'installation est activée."""
    @wraps(vue)
    def enveloppe(request, *args, **kwargs):
        if not option_active(OPTION):
            raise Http404("Option achats_stock non activée.")
        return vue(request, *args, **kwargs)
    return ecran(enveloppe)


def _erreur(request, e):
    messages.error(request, " ".join(e.messages) if hasattr(e, "messages") else str(e))


# --- Commandes fournisseurs ------------------------------------------------------------------

@achats
def commandes(request):
    filtre = request.GET.get("filtre", "en_cours")
    base = CommandeFournisseur.objects.select_related("fournisseur", "entrepot").prefetch_related("lignes")
    S = CommandeFournisseur.Statut
    filtres = {
        "en_cours": base.filter(statut__in=[S.BROUILLON, S.ENVOYEE, S.PARTIELLE]),
        "a_recevoir": base.filter(statut__in=[S.ENVOYEE, S.PARTIELLE]),
        "brouillon": base.filter(statut=S.BROUILLON),
        "recue": base.filter(statut=S.RECUE),
        "toutes": base,
    }
    noms = {"en_cours": "En cours", "a_recevoir": "À recevoir", "brouillon": "Brouillons", "recue": "Reçues",
            "toutes": "Toutes"}
    onglets = [(k, noms[k], q.count()) for k, q in filtres.items()]
    return render(request, "achats/commandes.html", {
        "commandes": filtres.get(filtre, filtres["en_cours"]), "onglets": onglets, "filtre": filtre,
        "nb_besoins": besoins_qs().count()})


def besoins_qs():
    """Lignes « à commander » des bons de commande ouverts, pas encore dans une commande fournisseur."""
    actives = [CommandeFournisseur.Statut.BROUILLON, CommandeFournisseur.Statut.ENVOYEE,
               CommandeFournisseur.Statut.PARTIELLE, CommandeFournisseur.Statut.RECUE]
    return (LigneBonCommande.objects
            .filter(approvisionnement=LigneBonCommande.Appro.A_COMMANDER)
            .exclude(bon_commande__statut__in=[BonCommande.Statut.TERMINE, BonCommande.Statut.ANNULE])
            .exclude(lignes_achat__commande__statut__in=actives)
            .select_related("bon_commande", "bon_commande__client", "article")
            .order_by("fournisseur", "bon_commande__numero", "id"))


@achats
def besoins(request):
    """Ce que les bons de commande demandent d'acheter : à regrouper par fournisseur."""
    lignes = list(besoins_qs())
    fournisseurs = Fournisseur.objects.filter(actif=True)
    if request.method == "POST":
        choisies = [l for l in lignes if str(l.pk) in request.POST.getlist("lignes")]
        fournisseur = fournisseurs.filter(pk=request.POST.get("fournisseur") or 0).first()
        if not choisies or fournisseur is None:
            messages.error(request, "Cochez au moins une ligne et choisissez le fournisseur.")
        else:
            cf = CommandeFournisseur.depuis_besoins(fournisseur, choisies, request.user)
            n = len({l.bon_commande_id for l in choisies})
            messages.success(request, f"Commande {cf.numero} préparée en brouillon pour {n} bon"
                                      f"{'s' if n > 1 else ''} de commande. Vérifiez les prix puis passez-la.")
            return redirect("achats_commande", pk=cf.pk)
    noms = {f.nom.lower(): f.pk for f in fournisseurs}
    for l in lignes:
        l.stock = quantite_en_stock(l.article) if l.article_id else None
        l.fournisseur_pk = noms.get((l.fournisseur or "").lower())
    return render(request, "achats/besoins.html", {"lignes": lignes, "fournisseurs": fournisseurs})


@achats
def commande(request, pk):
    cf = get_object_or_404(CommandeFournisseur.objects.select_related("fournisseur", "entrepot", "responsable"),
                           pk=pk)
    lignes = list(cf.lignes.select_related("article").prefetch_related("lignes_client__bon_commande__client"))
    return render(request, "achats/commande.html", {
        "cf": cf, "lignes": lignes, "receptions": cf.receptions.select_related("entrepot", "par")
        .prefetch_related("lignes__ligne_commande", "lignes__numeros_serie"),
        "bons": cf.bons_commande()})


@achats
def commande_modifier(request, pk=None):
    cf = get_object_or_404(CommandeFournisseur, pk=pk) if pk else None
    if cf and not cf.modifiable:
        messages.error(request, "Une commande passée ne se modifie plus : annulez-la et refaites-la.")
        return redirect("achats_commande", pk=pk)
    initial = {}
    if cf is None:
        initial = {"responsable": request.user, "entrepot": Entrepot.par_defaut()}
        f = Fournisseur.objects.filter(pk=request.GET.get("fournisseur") or 0).first()
        if f:
            initial.update(fournisseur=f, devise=f.devise)
    form = CommandeFournisseurForm(request.POST or None, instance=cf, initial=initial)
    lignes = LignesCFFormSet(request.POST or None, instance=cf or CommandeFournisseur(), prefix="lignes")
    if request.method == "POST" and form.is_valid() and lignes.is_valid():
        with transaction.atomic():
            cf = form.save()
            lignes.instance = cf
            lignes.save()
        messages.success(request, f"Commande {cf.numero} enregistrée.")
        return redirect("achats_commande", pk=cf.pk)
    return render(request, "achats/commande_formulaire.html", {"cf": cf, "form": form, "lignes": lignes})


@achats
@require_POST
def commande_action(request, pk):
    cf = get_object_or_404(CommandeFournisseur, pk=pk)
    action = request.POST.get("action")
    try:
        if action == "envoyer":
            cf.envoyer(request.POST.get("reference", "").strip())
            messages.success(request, f"Commande {cf.numero} passée. Les bons de commande servis sont à jour.")
        elif action == "annuler":
            cf.annuler()
            messages.success(request, f"Commande {cf.numero} annulée.")
        elif action == "supprimer" and cf.modifiable:
            numero = cf.numero
            cf.delete()
            messages.success(request, f"Brouillon {numero} supprimé.")
            return redirect("achats_commandes")
    except ValidationError as e:
        _erreur(request, e)
    return redirect("achats_commande", pk=pk)


@achats
def recevoir(request, pk):
    cf = get_object_or_404(CommandeFournisseur.objects.select_related("fournisseur", "entrepot"), pk=pk)
    if not cf.a_recevoir:
        messages.error(request, "Cette commande n'attend pas de réception.")
        return redirect("achats_commande", pk=pk)
    lignes = [l for l in cf.lignes.select_related("article", "article__reglage_stock") if l.reste > 0]
    entrepots = Entrepot.objects.filter(actif=True)
    if request.method == "POST":
        quantites, series = {}, {}
        try:
            for l in lignes:
                brut = request.POST.get(f"q_{l.pk}", "").replace(",", ".").strip() or "0"
                quantites[l.pk] = Decimal(brut)
                series[l.pk] = lire_series(request.POST.get(f"s_{l.pk}", ""))
            entrepot = entrepots.get(pk=request.POST.get("entrepot"))
            receptionner(cf, quantites, series=series, entrepot=entrepot, par=request.user,
                         bon_livraison=request.POST.get("bl", "").strip()[:60],
                         notes=request.POST.get("notes", "").strip())
        except (InvalidOperation, Entrepot.DoesNotExist):
            messages.error(request, "Quantité ou entrepôt invalide.")
        except ValidationError as e:
            _erreur(request, e)
        else:
            cf.refresh_from_db()
            messages.success(request, f"Réception enregistrée : commande {cf.get_statut_display().lower()}.")
            return redirect("achats_commande", pk=pk)
    for l in lignes:
        l.saisie_q = request.POST.get(f"q_{l.pk}", f"{l.reste:g}") if request.method == "POST" else f"{l.reste:g}"
        l.saisie_s = request.POST.get(f"s_{l.pk}", "")
    return render(request, "achats/recevoir.html", {
        "cf": cf, "lignes": lignes, "entrepots": entrepots,
        "entrepot_choisi": request.POST.get("entrepot") or (cf.entrepot_id or Entrepot.par_defaut().pk)})


# --- Fournisseurs ------------------------------------------------------------------------------

@achats
def fournisseurs(request):
    q = request.GET.get("q", "").strip()
    base = Fournisseur.objects.all() if request.GET.get("inactifs") == "1" else Fournisseur.objects.filter(actif=True)
    if q:
        base = base.filter(Q(nom__icontains=q) | Q(siren__icontains=q) | Q(email__icontains=q))
    return render(request, "achats/fournisseurs.html", {"fournisseurs": base, "q": q})


@achats
def fournisseur(request, pk):
    f = get_object_or_404(Fournisseur, pk=pk)
    return render(request, "achats/fournisseur.html", {
        "f": f, "tarifs": f.tarifs.select_related("article"),
        "commandes": f.commandes.prefetch_related("lignes")[:20]})


@achats
def fournisseur_modifier(request, pk=None):
    f = get_object_or_404(Fournisseur, pk=pk) if pk else None
    form = FournisseurForm(request.POST or None, instance=f)
    tarifs = TarifsFormSet(request.POST or None, instance=f or Fournisseur(), prefix="tarifs")
    if request.method == "POST" and form.is_valid() and tarifs.is_valid():
        with transaction.atomic():
            f = form.save()
            tarifs.instance = f
            tarifs.save()
        messages.success(request, "Fournisseur enregistré.")
        return redirect("achats_fournisseur", pk=f.pk)
    return render(request, "achats/fournisseur_formulaire.html", {"f": f, "form": form, "tarifs": tarifs})


# --- Stock -------------------------------------------------------------------------------------

def _somme(**filtre):
    return Coalesce(
        Subquery(MouvementStock.objects.filter(article=OuterRef("pk"), **filtre).values("article")
                 .annotate(s=Sum("quantite")).values("s")[:1]),
        Value(Decimal("0")), output_field=DecimalField(max_digits=12, decimal_places=2))


@achats
def stock(request):
    q = request.GET.get("q", "").strip()
    entrepots = list(Entrepot.objects.filter(actif=True))
    entrepot = next((e for e in entrepots if str(e.pk) == request.GET.get("entrepot")), None)
    filtre = {"entrepot": entrepot} if entrepot else {}
    articles = Article.objects.filter(type=Article.Type.PRODUIT)
    if not q:
        articles = articles.filter(Q(mouvements_stock__isnull=False) | Q(reglage_stock__stock_minimum__gt=0))
    articles = articles.distinct().select_related("reglage_stock").annotate(en_stock=_somme(**filtre))
    if q:
        articles = articles.filter(Q(libelle__icontains=q) | Q(reference__icontains=q)
                                   | Q(reference_fabricant__icontains=q) | Q(ean__icontains=q))
    a_commander = besoins_qs().filter(article__isnull=False).values("article").annotate(q=Sum("quantite"))
    attendus = dict(a_commander.values_list("article", "q"))
    lignes, valeur = [], Decimal("0")
    for a in articles.order_by("libelle"):
        r = getattr(a, "reglage_stock", None)
        a.minimum = r.stock_minimum if r else Decimal("0")
        a.alerte = a.minimum > 0 and a.en_stock < a.minimum
        a.cout = cout_moyen(a)
        a.valeur = (a.en_stock * a.cout).quantize(Decimal("0.01")) if a.cout and a.en_stock > 0 else Decimal("0")
        a.reserve = attendus.get(a.pk, Decimal("0"))
        valeur += a.valeur
        if request.GET.get("alertes") == "1" and not a.alerte:
            continue
        lignes.append(a)
    return render(request, "achats/stock.html", {
        "articles": lignes, "entrepots": entrepots, "entrepot": entrepot, "q": q, "valeur": valeur,
        "alertes": request.GET.get("alertes") == "1"})


@achats
def stock_article(request, pk):
    article = get_object_or_404(Article, pk=pk)
    reglage = ReglageStock.objects.filter(article=article).first() or ReglageStock(article=article)
    form_reglage = ReglageStockForm(request.POST if request.POST.get("formulaire") == "reglage" else None,
                                    instance=reglage, prefix="r")
    form_ajust = AjustementForm(request.POST if request.POST.get("formulaire") == "ajustement" else None,
                                prefix="a", initial={"entrepot": Entrepot.par_defaut()})
    form_transfert = TransfertForm(request.POST if request.POST.get("formulaire") == "transfert" else None,
                                   prefix="t")
    if request.method == "POST":
        quoi = request.POST.get("formulaire")
        try:
            if quoi == "reglage" and form_reglage.is_valid():
                form_reglage.save()
                messages.success(request, "Réglages du stock enregistrés.")
                return redirect("achats_stock_article", pk=pk)
            if quoi == "ajustement" and form_ajust.is_valid():
                d = form_ajust.cleaned_data
                m = ajuster(article, d["entrepot"], d["quantite"], par=request.user, motif=d["motif"],
                            cout_unitaire=d["cout_unitaire"])
                messages.success(request, f"Stock corrigé ({m.quantite:+g})." if m else "Stock déjà juste.")
                return redirect("achats_stock_article", pk=pk)
            if quoi == "transfert" and form_transfert.is_valid():
                d = form_transfert.cleaned_data
                transferer(article, d["origine"], d["destination"], d["quantite"], par=request.user,
                           series=lire_series(d["series"]))
                messages.success(request, "Transfert enregistré.")
                return redirect("achats_stock_article", pk=pk)
        except ValidationError as e:
            _erreur(request, e)
    par_entrepot = (MouvementStock.objects.filter(article=article).values("entrepot__nom")
                    .annotate(q=Sum("quantite")).order_by("entrepot__nom"))
    return render(request, "achats/stock_article.html", {
        "article": article, "par_entrepot": [p for p in par_entrepot if p["q"]],
        "total": quantite_en_stock(article), "cout": cout_moyen(article),
        "mouvements": article.mouvements_stock.select_related("entrepot", "par")[:100],
        "series": article.numeros_serie.select_related("entrepot", "client")[:200],
        "tarifs": article.tarifs_fournisseurs.select_related("fournisseur"),
        "form_reglage": form_reglage, "form_ajust": form_ajust, "form_transfert": form_transfert})


@achats
def mouvements(request):
    base = MouvementStock.objects.select_related("article", "entrepot", "par")
    type_ = request.GET.get("type", "")
    if type_ in MouvementStock.Type.values:
        base = base.filter(type=type_)
    page = Paginator(base, 100).get_page(request.GET.get("page"))
    onglets = [("", "Tous", MouvementStock.objects.count())] + [
        (k, v, MouvementStock.objects.filter(type=k).count()) for k, v in MouvementStock.Type.choices]
    return render(request, "achats/mouvements.html", {"page": page, "onglets": onglets, "type": type_})


@achats
def series(request):
    q = request.GET.get("q", "").strip()
    base = NumeroSerie.objects.select_related("article", "entrepot", "client",
                                              "ligne_reception__reception__commande__fournisseur",
                                              "ligne_livraison__bon_livraison")
    if q:
        base = base.filter(Q(numero__icontains=q) | Q(article__libelle__icontains=q) | Q(client__nom__icontains=q))
    page = Paginator(base, 100).get_page(request.GET.get("page"))
    return render(request, "achats/series.html", {"page": page, "q": q})


@achats
def entrepots(request):
    return render(request, "achats/entrepots.html", {"entrepots": Entrepot.objects.all()})


@achats
def entrepot_modifier(request, pk=None):
    e = get_object_or_404(Entrepot, pk=pk) if pk else None
    form = EntrepotForm(request.POST or None, instance=e)
    if request.method == "POST" and form.is_valid():
        form.save()
        messages.success(request, "Entrepôt enregistré.")
        return redirect("achats_entrepots")
    return render(request, "espace/formulaire.html", {
        "form": form, "titre": e.nom if e else "Nouvel entrepôt", "retour": "/achats/entrepots/",
        "fil": [("Stock", "/achats/stock/"), ("Entrepôts", "/achats/entrepots/")]})


# --- Bons de livraison -------------------------------------------------------------------------

@achats
def livraisons(request):
    filtre = request.GET.get("filtre", "brouillon")
    base = BonLivraison.objects.select_related("client", "bon_commande", "entrepot").prefetch_related("lignes")
    filtres = {"brouillon": base.filter(statut=BonLivraison.Statut.BROUILLON),
               "livre": base.filter(statut=BonLivraison.Statut.LIVRE), "tous": base}
    noms = {"brouillon": "À livrer", "livre": "Livrés", "tous": "Tous"}
    return render(request, "achats/livraisons.html", {
        "bons": filtres.get(filtre, filtres["brouillon"]), "filtre": filtre,
        "onglets": [(k, noms[k], v.count()) for k, v in filtres.items()]})


@achats
@require_POST
def livraison_depuis_bc(request, bc_pk):
    bc = get_object_or_404(BonCommande, pk=bc_pk)
    bl = BonLivraison.depuis_bon_commande(bc, par=request.user)
    messages.success(request, f"Bon de livraison {bl.numero} préparé. Vérifiez les quantités et les n° de série.")
    return redirect("achats_livraison_modifier", pk=bl.pk)


@achats
def livraison(request, pk):
    bl = get_object_or_404(BonLivraison.objects.select_related("client", "site", "bon_commande", "entrepot"), pk=pk)
    lignes = list(bl.lignes.select_related("article"))
    for l in lignes:
        l.series = lire_series(l.numeros_serie)
        l.dispo = quantite_en_stock(l.article, bl.entrepot) if l.article_id else None
    return render(request, "achats/livraison.html", {"bl": bl, "lignes": lignes})


@achats
def livraison_modifier(request, pk=None):
    bl = get_object_or_404(BonLivraison, pk=pk) if pk else None
    if bl and bl.statut != BonLivraison.Statut.BROUILLON:
        messages.error(request, "Ce bon de livraison est validé : il ne se modifie plus.")
        return redirect("achats_livraison", pk=pk)
    form = BonLivraisonForm(request.POST or None, instance=bl,
                            initial={} if bl else {"entrepot": Entrepot.par_defaut()})
    lignes = LignesBLFormSet(request.POST or None, instance=bl or BonLivraison(), prefix="lignes")
    if request.method == "POST" and form.is_valid() and lignes.is_valid():
        with transaction.atomic():
            bl = form.save(commit=False)
            bl.par = bl.par or request.user
            bl.save()
            lignes.instance = bl
            lignes.save()
        messages.success(request, f"Bon de livraison {bl.numero} enregistré.")
        return redirect("achats_livraison", pk=bl.pk)
    return render(request, "achats/livraison_formulaire.html", {"bl": bl, "form": form, "lignes": lignes})


@achats
@require_POST
def livraison_action(request, pk):
    bl = get_object_or_404(BonLivraison, pk=pk)
    action = request.POST.get("action")
    try:
        if action == "valider":
            bl.valider(par=request.user)
            messages.success(request, f"Bon de livraison {bl.numero} validé : le stock est à jour.")
        elif action == "annuler" and bl.statut == BonLivraison.Statut.BROUILLON:
            bl.statut = BonLivraison.Statut.ANNULE
            bl.save(update_fields=["statut"])
            messages.success(request, f"Bon de livraison {bl.numero} annulé.")
    except ValidationError as e:
        _erreur(request, e)
    return redirect("achats_livraison", pk=pk)
