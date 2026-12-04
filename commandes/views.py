"""Écrans des bons de commande et prise de rendez-vous."""
import logging
import uuid
from datetime import timedelta
from urllib.parse import urlencode

from django.conf import settings
from django.contrib import messages
from django.core.mail import EmailMessage
from django.db import transaction
from django.db.models import Q
from django.http import HttpResponseBadRequest, HttpResponseForbidden, JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import NoReverseMatch, reverse
from django.utils import timezone
from django.views.decorators.csrf import csrf_exempt
from django.views.decorators.http import require_POST

from config.theme import societe_nom
from commercial.models import Activite, Proposition
from espace.views import ecran

from . import agenda
from .forms import BonCommandeForm, LignesBCFormSet, PlanifierForm, PropositionRdvForm
from .models import BonCommande, LigneBonCommande, RendezVous
from django.utils.formats import date_format
from django.utils.translation import gettext as _
from langues.services import en_langue_documents

journal = logging.getLogger(__name__)


# --- Liste et fiche ----------------------------------------------------------

@ecran
def liste(request):
    filtre = request.GET.get("filtre", "ouverts")
    base = (BonCommande.objects.select_related("client", "proposition", "responsable")
            .prefetch_related("lignes", "rendez_vous"))
    ouverts = base.exclude(statut__in=[BonCommande.Statut.TERMINE, BonCommande.Statut.ANNULE])
    sur_place = Q(lignes__type=LigneBonCommande.Type.INTERVENTION)
    rdv_pris = Q(rendez_vous__statut=RendezVous.Statut.CONFIRME)
    filtres = {
        "ouverts": ouverts,
        "rdv": ouverts.filter(sur_place).exclude(rdv_pris).distinct(),
        "commander": ouverts.filter(lignes__approvisionnement=LigneBonCommande.Appro.A_COMMANDER).distinct(),
        "brouillon": base.filter(statut=BonCommande.Statut.BROUILLON),
        "termine": base.filter(statut=BonCommande.Statut.TERMINE),
        "tous": base,
    }
    noms = {"ouverts": _("En cours"), "rdv": _("RDV à prendre"), "commander": _("À commander"),
            "brouillon": _("Brouillons"), "termine": _("Terminés"), "tous": _("Tous")}
    onglets = [(k, noms[k], q.count()) for k, q in filtres.items()]
    return render(request, "commandes/liste.html", {
        "bons": filtres.get(filtre, filtres["ouverts"]), "onglets": onglets, "filtre": filtre})


@ecran
def fiche(request, pk):
    bc = get_object_or_404(BonCommande.objects.select_related(
        "client", "opportunite", "proposition", "contact", "responsable"), pk=pk)
    return render(request, "commandes/fiche.html", {
        "bc": bc,
        "lignes": bc.lignes.select_related("article"),
        "rendez_vous": bc.rendez_vous.all(),
        "lien_rdv": agenda.lien_reservation(bc),
        "agenda_configure": agenda.agenda_configure(),
        "maintenant": timezone.now(),
        "fournisseurs": fournisseurs_actifs(bc),
        "achats": achats_du_bc(request, bc),
    })


def achats_du_bc(request, bc):
    """Commandes fournisseurs et bons de livraison du BC, si le module Achats et stock est ouvert."""
    from droits.modules import peut
    if not peut(request, "achats"):
        return None
    from achats.models import BonLivraison, CommandeFournisseur
    return {"commandes": CommandeFournisseur.objects.filter(lignes__lignes_client__bon_commande=bc)
                         .select_related("fournisseur").distinct(),
            "livraisons": BonLivraison.objects.filter(bon_commande=bc)}


def fournisseurs_actifs(bc):
    """Catalogues des grossistes branchés (TD SYNNEX, Ingram), cherchés sur la 1re référence à commander."""
    from integrations.registre import est_actif
    ligne = next(iter(bc.lignes_a_commander), None)
    if ligne is None:
        return []
    cherche = urlencode({"q": ligne.reference_fournisseur or ligne.libelle})
    liens = []
    for code, nom, nom_url in (("tdsynnex", _("TD SYNNEX"), "tdsynnex_catalogue"),
                               ("ingram", _("Ingram"), "ingram_catalogue")):
        if est_actif(code):
            try:
                liens.append((nom, f"{reverse(nom_url)}?{cherche}"))
            except NoReverseMatch:
                pass
    return liens


@ecran
def modifier(request, pk):
    bc = get_object_or_404(BonCommande, pk=pk)
    if not bc.est_ouvert:
        messages.error(request, _("Ce bon de commande est clos : le rouvrir pour le modifier."))
        return redirect("bon_commande", pk=pk)
    form = BonCommandeForm(request.POST or None, instance=bc)
    lignes = LignesBCFormSet(request.POST or None, instance=bc, prefix="lignes")
    if request.method == "POST" and form.is_valid() and lignes.is_valid():
        with transaction.atomic():
            form.save()
            lignes.save()
            if any(l.commande_fournisseur for l in bc.lignes.all()):
                bc.avancer()
        messages.success(request, _("Bon de commande enregistré."))
        return redirect("bon_commande", pk=pk)
    return render(request, "commandes/formulaire.html", {"bc": bc, "form": form, "lignes": lignes})


@ecran
@require_POST
def changer_statut(request, pk):
    bc = get_object_or_404(BonCommande, pk=pk)
    action = request.POST.get("action")
    if action == "confirmer" and bc.statut == BonCommande.Statut.BROUILLON:
        bc.confirmer()
        messages.success(request, (_("Bon de commande %(numero)s confirmé.") % {"numero": bc.numero}))
    elif action == "terminer" and bc.est_ouvert:
        bc.statut = BonCommande.Statut.TERMINE
        bc.save(update_fields=["statut", "modifie_le"])
        messages.success(request, (_("Bon de commande %(numero)s terminé.") % {"numero": bc.numero}))
    elif action == "annuler" and bc.est_ouvert:
        bc.statut = BonCommande.Statut.ANNULE
        bc.save(update_fields=["statut", "modifie_le"])
        bc.relances_rdv().update(fait=True, fait_le=timezone.now(), resultat=_("Bon de commande annulé."))
        messages.success(request, (_("Bon de commande %(numero)s annulé.") % {"numero": bc.numero}))
    elif action == "rouvrir" and not bc.est_ouvert:
        bc.statut = BonCommande.Statut.CONFIRME if bc.confirme_le else BonCommande.Statut.BROUILLON
        bc.save(update_fields=["statut", "modifie_le"])
        messages.success(request, (_("Bon de commande %(numero)s rouvert.") % {"numero": bc.numero}))
    return redirect("bon_commande", pk=pk)


@ecran
@require_POST
def depuis_devis(request, proposition_pk):
    """Pour un devis accepté avant l'arrivée des bons de commande, ou un BC supprimé."""
    prop = get_object_or_404(Proposition, pk=proposition_pk)
    if prop.statut != Proposition.Statut.ACCEPTEE:
        messages.error(request, _("Seul un devis accepté donne un bon de commande."))
        return redirect("proposition", pk=prop.pk)
    bc, cree = BonCommande.depuis_devis(prop, request.user)
    if cree:
        messages.success(request, (_("Bon de commande %(numero)s créé en brouillon.") % {"numero": bc.numero}))
    return redirect("bon_commande", pk=bc.pk)


# --- Rendez-vous ---------------------------------------------------------------

def enregistrer_rdv(bc, debut, fin, *, source, uid, lieu="", participant=""):
    """Note le rendez-vous, solde la relance « Prendre rendez-vous » et passe le BC en cours."""
    rdv = RendezVous.objects.create(bon_commande=bc, debut=debut, fin=fin, lieu=lieu[:300],
                                    source=source, uid=uid, participant=participant[:200])
    quand = timezone.localtime(debut)
    bc.relances_rdv().update(fait=True, fait_le=timezone.now(),
                             resultat=(_("Rendez-vous pris pour le %(quand)s.") % {"quand": date_format(quand, "SHORT_DATETIME_FORMAT")}))
    Activite.objects.create(
        type=Activite.Type.RDV, objet=f"Intervention {bc.client.nom} ({bc.numero}) à {quand:%H:%M}",
        echeance=quand.date(), client=bc.client, opportunite=bc.opportunite,
        responsable=bc.responsable)
    bc.avancer()
    return rdv


@en_langue_documents
def message_par_defaut(bc, lien, user):
    contact = bc.contact
    bonjour = (_("Bonjour %(valeur)s,") % {"valeur": contact.prenom or contact.nom}) if contact else _("Bonjour,")
    lignes = "\n".join(f"  - {l.libelle}" for l in bc.lignes_sur_place) or f"  - {bc.objet}"
    devis = (_("votre devis %(numero)s") % {"numero": bc.proposition.numero}) if bc.proposition else _("votre commande")
    signature = user.get_full_name() or (_("L'équipe %(PSA_SOCIETE_NOM)s") % {"PSA_SOCIETE_NOM": societe_nom()})
    corps = _("Merci pour votre confiance : %(devis)s est validé.\n"
              "Pour l'intervention prévue :\n%(lignes)s\n\n"
              "choisissez le créneau qui vous convient ici :\n%(lien)s\n\n"
              "Vous recevrez une confirmation par e-mail avec tous les détails.") % {
        "devis": devis, "lignes": lignes, "lien": lien}
    return (f"{bonjour}\n\n{corps}\n\n" + _("Bien cordialement,")
            + f"\n{signature}\n{societe_nom()}")


@ecran
def proposer_rdv(request, pk):
    bc = get_object_or_404(BonCommande.objects.select_related("client", "contact", "proposition"), pk=pk)
    lien = agenda.lien_reservation(bc)
    if not lien:
        messages.error(request, _("La prise de rendez-vous n'est pas réglée (CALDIY_URL, CALDIY_TYPE_RDV)."))
        return redirect("bon_commande", pk=pk)
    form = PropositionRdvForm(request.POST or None, initial={
        "destinataire": bc.email_rdv, "message": message_par_defaut(bc, lien, request.user)})
    if request.method == "POST" and form.is_valid():
        mail = EmailMessage(
            subject=(_("%(PSA_SOCIETE_NOM)s · choisissez la date de votre intervention (%(numero)s)") % {"PSA_SOCIETE_NOM": societe_nom(), "numero": bc.numero}),
            body=form.cleaned_data["message"], from_email=settings.DEFAULT_FROM_EMAIL,
            to=[form.cleaned_data["destinataire"]],
            reply_to=[request.user.email] if request.user.email else None)
        try:
            mail.send()
        except Exception as e:  # SMTP indisponible : on le dit sans perdre la saisie
            journal.warning("Envoi du lien de RDV %s impossible : %s", bc.numero, e)
            messages.error(request, (_("L'e-mail n'est pas parti : %(e)s") % {"e": e}))
        else:
            bc.rdv_propose_le = timezone.now()
            bc.save(update_fields=["rdv_propose_le", "modifie_le"])
            bc.relances_rdv().update(
                echeance=timezone.localdate() + timedelta(days=3),
                objet=(_("Prendre rendez-vous (lien envoyé, relancer si rien) pour le bon de commande %(numero)s") % {"numero": bc.numero}))
            messages.success(request, (_("Lien de rendez-vous envoyé à %(valeur)s. Le rendez-vous s'ajoutera ici dès que le client l'aura choisi.") % {"valeur": form.cleaned_data['destinataire']}))
            return redirect("bon_commande", pk=pk)
    return render(request, "commandes/rdv_proposer.html", {"bc": bc, "form": form, "lien": lien})


@ecran
def planifier_rdv(request, pk):
    bc = get_object_or_404(BonCommande.objects.select_related("client", "contact"), pk=pk)
    site = bc.client.sites.first()
    lieu = ", ".join(x for x in (site.adresse, f"{site.code_postal} {site.commune}".strip()) if x) if site else ""
    form = PlanifierForm(request.POST or None, initial={"lieu": lieu})
    if request.method == "POST" and form.is_valid():
        debut = form.cleaned_data["debut"]
        fin = debut + timedelta(minutes=form.cleaned_data["duree"])
        with transaction.atomic():
            rdv = enregistrer_rdv(bc, debut, fin, source=RendezVous.Source.AGENDA,
                                  uid=f"psa-{bc.numero}-{uuid.uuid4().hex[:12]}@{agenda.domaine_uid()}",
                                  lieu=form.cleaned_data["lieu"],
                                  participant=str(bc.contact) if bc.contact else "")
        try:
            agenda.ecrire(rdv)
        except agenda.AgendaIndisponible as e:
            messages.warning(request, (_("Rendez-vous noté dans le PSA, mais pas dans l'agenda Nextcloud : %(e)s") % {"e": e}))
        else:
            rdv.agenda_ok = True
            rdv.save(update_fields=["agenda_ok"])
            messages.success(request, _("Rendez-vous noté et ajouté au calendrier de travail Nextcloud."))
        return redirect("bon_commande", pk=pk)
    return render(request, "commandes/rdv_planifier.html", {
        "bc": bc, "form": form, "agenda_configure": agenda.agenda_configure()})


@ecran
@require_POST
def annuler_rdv(request, pk):
    rdv = get_object_or_404(RendezVous.objects.select_related("bon_commande"), pk=pk)
    annuler(rdv)
    try:
        agenda.effacer(rdv)
    except agenda.AgendaIndisponible as e:
        messages.warning(request, (_("Rendez-vous annulé dans le PSA ; à retirer à la main de l'agenda : %(e)s") % {"e": e}))
    else:
        messages.success(request, _("Rendez-vous annulé.") + (
            _(" Pensez à prévenir le client et à annuler aussi sur cal.diy.")
            if rdv.source == RendezVous.Source.CALDIY else ""))
    return redirect("bon_commande", pk=rdv.bon_commande_id)


def annuler(rdv):
    rdv.statut = RendezVous.Statut.ANNULE
    rdv.save(update_fields=["statut"])
    bc = rdv.bon_commande
    if bc.besoin_rdv and not bc.relances_rdv().exists():
        Activite.objects.create(type=Activite.Type.RDV,
                                objet=f"Reprendre rendez-vous (annulé) pour le bon de commande {bc.numero}",
                                client=bc.client, opportunite=bc.opportunite, responsable=bc.responsable)


# --- Webhook cal.diy ---------------------------------------------------------------

def _bon_commande_de(infos):
    if infos["numero"]:
        bc = BonCommande.objects.filter(numero=infos["numero"]).first()
        if bc:
            return bc
    if infos["email"]:
        email = infos["email"]
        for bc in (BonCommande.objects.filter(Q(contact__email__iexact=email) | Q(client__email__iexact=email))
                   .exclude(statut__in=[BonCommande.Statut.TERMINE, BonCommande.Statut.ANNULE])
                   .order_by("-cree_le")):
            if bc.besoin_rdv:
                return bc
    return None


@csrf_exempt
@require_POST
def webhook_caldiy(request):
    """Réservation prise, déplacée ou annulée sur cal.diy."""
    if not agenda.signature_valide(request.body, request.headers.get("X-Cal-Signature-256", "")):
        return HttpResponseForbidden(_("Signature absente ou invalide."))
    donnees = agenda.corps_json(request)
    if donnees is None:
        return HttpResponseBadRequest(_("JSON attendu."))
    if donnees.get("triggerEvent") == "PING":
        return JsonResponse({"ok": True})
    infos = agenda.lire_reservation(donnees)
    if infos is None:
        return JsonResponse({"ok": True, "ignore": _("réservation incomplète")})
    evenement = infos["evenement"]
    # Rendez-vous pris depuis le portail support (créneau de 15 min sur un ticket, RDV commercial).
    from support.rendezvous import traiter_webhook
    with transaction.atomic():
        resume = traiter_webhook(infos, infos["metadata"])
    if resume is not None:
        return JsonResponse({"ok": True, **resume})
    with transaction.atomic():
        if evenement in ("BOOKING_CANCELLED", "BOOKING_REJECTED", "BOOKING_RESCHEDULED"):
            uid = infos["ancien_uid"] if evenement == "BOOKING_RESCHEDULED" else infos["uid"]
            for rdv in RendezVous.objects.filter(uid=uid, statut=RendezVous.Statut.CONFIRME):
                annuler(rdv)
            if evenement != "BOOKING_RESCHEDULED":
                return JsonResponse({"ok": True})
        if evenement not in ("BOOKING_CREATED", "BOOKING_RESCHEDULED"):
            return JsonResponse({"ok": True, "ignore": evenement})
        if not (infos["debut"] and infos["fin"]):
            return JsonResponse({"ok": True, "ignore": _("dates absentes")})
        if RendezVous.objects.filter(uid=infos["uid"]).exists():
            return JsonResponse({"ok": True, "deja": True})
        bc = _bon_commande_de(infos)
        if bc is None:
            return JsonResponse({"ok": True, "ignore": _("aucun bon de commande")})
        rdv = enregistrer_rdv(bc, infos["debut"], infos["fin"], source=RendezVous.Source.CALDIY,
                              uid=infos["uid"], lieu=infos["lieu"],
                              participant=infos["nom"] or infos["email"])
    journal.info("Rendez-vous cal.diy %s rattaché au bon de commande %s.", rdv.uid, bc.numero)
    return JsonResponse({"ok": True, "bon_commande": bc.numero})
