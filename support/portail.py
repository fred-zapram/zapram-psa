"""Portail client : demandes, suivi, base de connaissances, forfait."""
from functools import wraps

from django.conf import settings
from django.contrib import messages
from django.contrib.auth import logout
from django.db.models import F, Q
from django.contrib.auth import get_user_model
from django.http import Http404, HttpResponse, JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.views.decorators.http import require_POST

from clients.models import Client

from . import rendezvous, services
from .forms import (CHANGEMENTS_MANAGER, FORMULAIRES_CHANGEMENT, DemandePortailForm, MessagePortailForm,
                    SatisfactionForm)
from .models import (Article, CategorieArticle, Message, PieceJointe, Ticket, consommation_forfait_minutes,
                     duree_lisible, forfait_actif, solde_forfait_minutes)
from .oidc import relier_contact
from .views import _servir
from django.utils.translation import gettext as _


def client_portail(vue):
    """Compte connecté et relié à un contact du CRM."""
    @wraps(vue)
    def enveloppe(request, *args, **kwargs):
        if not request.user.is_authenticated:
            return redirect(f"{reverse('portail_connexion')}?next={request.path}")
        acces = getattr(request.user, "acces_portail", None) or relier_contact(request.user)
        if not acces or not acces.actif:
            return render(request, "support/portail/non_relie.html", {"coupe": bool(acces)}, status=403)
        request.acces = acces
        return vue(request, *args, **kwargs)
    return enveloppe


def manager_requis(vue):
    """Réservé aux managers de l'entreprise (après client_portail)."""
    @wraps(vue)
    def enveloppe(request, *args, **kwargs):
        if not request.acces.manager:
            raise Http404
        return vue(request, *args, **kwargs)
    return enveloppe


def _clients(acces):
    return Client.objects.filter(contacts=acces.contact).order_by("nom")


def _ticket(request, numero):
    t = request.acces.tickets().filter(numero=numero).select_related("client", "demandeur").first()
    if not t:
        raise Http404
    return t


def connexion(request):
    if request.user.is_authenticated:
        return redirect("portail_accueil")
    from .public import inscription_ouverte
    return render(request, "support/portail/connexion.html", {
        "oidc": settings.SUPPORT_OIDC_ACTIVE, "next": request.GET.get("next", "/"),
        "refus": request.GET.get("refus"), "inscription": inscription_ouverte()})


@require_POST
def deconnexion(request):
    url = None
    if settings.SUPPORT_OIDC_ACTIVE and request.session.get("oidc_id_token"):
        from .oidc import url_deconnexion_portail
        url = url_deconnexion_portail(request)
    logout(request)
    return redirect(url or "portail_connexion")


@client_portail
def accueil(request):
    acces = request.acces
    qs = acces.tickets().select_related("client", "demandeur").order_by("-numero")
    filtre = request.GET.get("filtre", "en_cours")
    if filtre == "en_cours":
        qs = qs.exclude(statut__in=Ticket.STATUTS_TERMINES)
    elif filtre == "termines":
        qs = qs.filter(statut__in=Ticket.STATUTS_TERMINES)
    forfaits = []
    for c in _clients(acces):
        f = forfait_actif(c) or c.contrats.filter(type="heures").order_by("-debut").first()
        if f:
            total = int(f.heures_incluses * 60)
            solde = solde_forfait_minutes(f)
            forfaits.append({"client": c, "f": f, "solde": duree_lisible(max(solde, 0)),
                             "conso": duree_lisible(consommation_forfait_minutes(f)),
                             "pct": min(100, int(100 * max(total - solde, 0) / total)) if total else 100,
                             "bas": total and solde <= total * 0.2})
    attente = acces.tickets().filter(statut=Ticket.Statut.ATTENTE_CLIENT).count()
    return render(request, "support/portail/accueil.html", {
        "tickets": qs[:100], "filtre": filtre, "forfaits": forfaits, "attente": attente})


@client_portail
def nouveau(request):
    clients = _clients(request.acces)
    form = DemandePortailForm(request.POST or None, request.FILES or None, clients=clients)
    if request.method == "POST" and form.is_valid():
        d = form.cleaned_data
        client = d["client"] or clients.first()
        if client and not clients.filter(pk=client.pk).exists():
            raise Http404
        t = services.creer_ticket(
            sujet=d["sujet"], description=d["description"], client=client, demandeur=request.acces.contact,
            canal=Ticket.Canal.PORTAIL, fichiers=d["fichiers"], **form.champs_ticket())
        form.apres_creation(t, connecte=True)
        messages.success(request, (_("Votre demande %(reference)s est enregistrée. Nous revenons vers vous rapidement.") % {"reference": t.reference}))
        return redirect("portail_ticket", numero=t.numero)
    return render(request, "support/portail/nouveau.html", {"form": form})


@client_portail
def ticket(request, numero):
    t = _ticket(request, numero)
    form = MessagePortailForm(request.POST or None, request.FILES or None)
    if request.method == "POST" and form.is_valid():
        m = services.message_client(t, texte=form.cleaned_data["texte"], contact=request.acces.contact,
                                    fichiers=form.cleaned_data["fichiers"])
        messages.success(request, _("Message envoyé."))
        return redirect("portail_ticket", numero=m.ticket.numero)
    fil = (t.messages.filter(type__in=(Message.Type.REPONSE, Message.Type.CLIENT))
           .select_related("auteur", "auteur_contact").prefetch_related("pieces_jointes"))
    return render(request, "support/portail/ticket.html", {
        "t": t, "fil": fil, "form": form, "satisfaction": SatisfactionForm(),
        "choix_satisfaction": Ticket.Satisfaction.choices})


@client_portail
@require_POST
def resolu(request, numero):
    t = _ticket(request, numero)
    if t.est_ouvert:
        t.statut = Ticket.Statut.RESOLU
        t.save()
        services.evenement(t, _("Le client a indiqué que sa demande est réglée."))
        messages.success(request, _("Merci ! La demande est marquée comme résolue."))
    return redirect("portail_ticket", numero=numero)


@client_portail
@require_POST
def avis(request, numero):
    t = _ticket(request, numero)
    form = SatisfactionForm(request.POST)
    if t.statut in Ticket.STATUTS_TERMINES and form.is_valid():
        t.satisfaction = form.cleaned_data["note"]
        t.satisfaction_commentaire = form.cleaned_data["commentaire"]
        t.save(update_fields=["satisfaction", "satisfaction_commentaire", "modifie_le"])
        messages.success(request, _("Merci pour votre avis."))
    return redirect("portail_ticket", numero=numero)


@client_portail
def fichier(request, pk):
    pj = get_object_or_404(PieceJointe.objects.select_related("message__ticket"), pk=pk)
    if not pj.message.visible_client or not request.acces.tickets().filter(pk=pj.message.ticket_id).exists():
        raise Http404
    return _servir(pj)


@client_portail
def aide(request):
    q = request.GET.get("q", "").strip()
    articles = Article.publics().select_related("rubrique")
    if q:
        articles = articles.filter(Q(titre__icontains=q) | Q(contenu__icontains=q) | Q(mots_cles__icontains=q)
                                   | Q(resume__icontains=q))
    rubriques = CategorieArticle.objects.filter(articles__in=Article.publics()).distinct()
    return render(request, "support/portail/aide.html", {"articles": articles, "q": q, "rubriques": rubriques})


@client_portail
def article(request, slug):
    a = get_object_or_404(Article.publics(), slug=slug)
    Article.objects.filter(pk=a.pk).update(vues=F("vues") + 1)
    if request.method == "POST" and request.POST.get("utile") in ("oui", "non"):
        champ = "utile_oui" if request.POST["utile"] == "oui" else "utile_non"
        Article.objects.filter(pk=a.pk).update(**{champ: F(champ) + 1})
        messages.success(request, _("Merci pour votre retour."))
        return redirect("portail_article", slug=slug)
    return render(request, "support/portail/article.html", {"a": a})


@client_portail
def suggestions(request):
    q = request.GET.get("q", "")
    return JsonResponse({"articles": [
        {"titre": a.titre, "resume": a.resume, "url": reverse("portail_article", args=[a.slug])}
        for a in Article.rechercher(q)[:3]]})


# --- Demandes de changement et rendez-vous ----------------------------------------

@client_portail
def demandes(request):
    """Choix du type de demande : incident, arrivée, départ, application, rendez-vous."""
    return render(request, "support/portail/demandes.html", {
        "formulaires": [f for code, f in FORMULAIRES_CHANGEMENT.items()
                        if request.acces.manager or code not in CHANGEMENTS_MANAGER],
        "commercial": rendezvous.commercial_disponible()})


@client_portail
def changement(request, code):
    classe = FORMULAIRES_CHANGEMENT.get(code)
    if classe is None or (code in CHANGEMENTS_MANAGER and not request.acces.manager):
        raise Http404
    clients = _clients(request.acces)
    form = classe(request.POST or None, clients=clients)
    if request.method == "POST" and form.is_valid():
        client = form.cleaned_data["client"] or clients.first()
        if client and not clients.filter(pk=client.pk).exists():
            raise Http404
        contact = request.acces.contact
        t = services.creer_ticket(
            sujet=form.sujet(), description=form.description(contact), client=client, demandeur=contact,
            canal=Ticket.Canal.PORTAIL, type=Ticket.Type.CHANGEMENT, etiquettes=form.etiquette)
        messages.success(request, (_("Votre demande %(reference)s est enregistrée. Nous revenons vers vous rapidement.") % {"reference": t.reference}))
        return redirect("portail_ticket", numero=t.numero)
    return render(request, "support/portail/changement.html", {"form": form})


@client_portail
def rdv_commercial(request):
    clients = _clients(request.acces)
    client = clients.filter(pk=request.GET.get("client")).first() if str(request.GET.get("client", "")).isdigit() \
        else clients.first()
    lien = rendezvous.lien_cal_commercial(request.acces.contact, client) if rendezvous.commercial_disponible() else ""
    if not lien:
        raise Http404
    return redirect(lien)


@client_portail
def rdv_support(request, numero):
    """Lien glissé par l'agent dans sa réponse : réservation de 15 min dans SON agenda."""
    t = _ticket(request, numero)
    agent = get_user_model().objects.filter(pk=request.GET.get("agent") if str(request.GET.get("agent", "")).isdigit()
                                            else None, is_staff=True, is_active=True).first()
    lien = rendezvous.lien_cal_support(t, agent, request.acces.contact) if agent else ""
    if not lien:
        messages.error(request, _("Ce lien de rendez-vous n'est plus valable. Écrivez-nous ici, nous vous rappelons."))
        return redirect("portail_ticket", numero=numero)
    return redirect(lien)


# --- Devis et factures (managers) -------------------------------------------------

@client_portail
@manager_requis
def documents(request):
    from integrations_docuseal.models import Signature
    devis = (request.acces.devis().select_related("opportunite__client")
             .prefetch_related("lignes").order_by("-cree_le")[:50])
    signatures = {s.proposition_id: s for s in Signature.objects.filter(proposition__in=[d.pk for d in devis])}
    for d in devis:
        d.signature_en_cours = signatures.get(d.pk)
    factures = request.acces.factures().select_related("client").order_by("-date", "-pennylane_id")[:100]
    return render(request, "support/portail/documents.html", {
        "devis": devis, "factures": factures, "plusieurs": _clients(request.acces).count() > 1})


@client_portail
@manager_requis
def devis_pdf(request, pk):
    from commercial.pdf import pdf_devis
    prop = get_object_or_404(request.acces.devis().select_related("opportunite__client", "opportunite__contact"),
                             pk=pk)
    reponse = HttpResponse(pdf_devis(prop), content_type="application/pdf")
    reponse["Content-Disposition"] = f'inline; filename="Devis {prop.numero} v{prop.version}.pdf"'
    return reponse


@client_portail
@manager_requis
def facture_pdf(request, pk):
    from integrations.registre import connecteur, est_actif
    from integrations_pennylane.services import lien_pdf
    document = get_object_or_404(request.acces.factures(), pk=pk)
    try:
        if not est_actif("pennylane"):
            raise ValueError(_("Pennylane coupé"))
        return redirect(lien_pdf(connecteur("pennylane").api(), document))
    except Exception:  # connecteur coupé, Pennylane indisponible, PDF pas prêt
        messages.error(request, _("Le PDF de cette facture n'est pas disponible pour le moment. Réessayez plus tard."))
        return redirect("portail_documents")
