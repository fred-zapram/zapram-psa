"""Écrans et points d'entrée de Sign (Docuseal), sous /integrations/docuseal/.

Les écrans de l'équipe sont contrôlés par integrations.middleware (connecteur activé, module Commercial).
Deux adresses répondent sans connexion, pour Sign lui-même : le PDF à importer (jeton aléatoire, valable
2 heures, une seule signature « à importer ») et le webhook (secret partagé dans un en-tête).
"""
import hmac
import json
import logging
import os
import posixpath

from django.contrib import messages
from django.http import FileResponse, Http404, HttpResponse, JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils import timezone
from django.views.decorators.csrf import csrf_exempt
from django.views.decorators.http import require_POST

from commercial.models import Proposition
from espace.views import ecran
from integrations.base import ErreurConnecteur
from integrations.models import JournalSynchro
from integrations.registre import actif

from . import services
from .models import Signature
from django.utils.translation import gettext as _

log = logging.getLogger("integrations")


def _connecteur():
    c = actif("docuseal")
    if c is None:
        raise Http404("Sign n'est pas activé.")
    return c


def _journaliser(c, action, libelle, par, ok, message, origine="manuel", sens="sortant"):
    JournalSynchro.objects.create(
        integration=c.integration, action=action, libelle=libelle, sens=sens, origine=origine,
        statut="ok" if ok else "erreur", par=par, message=message[:1000], fin=timezone.now(),
        mis_a_jour=1 if ok else 0, erreurs=0 if ok else 1)


@ecran
def signatures(request):
    _connecteur()
    statut = request.GET.get("statut", "")
    base = Signature.objects.select_related("proposition__opportunite__client")
    onglets = [("", "Toutes", base.count())] + [
        (k, v, base.filter(statut=k).count()) for k, v in Signature.Statut.choices if base.filter(statut=k).exists()]
    return render(request, "integrations_docuseal/signatures.html", {
        "signatures": base.filter(statut=statut) if statut else base, "onglets": onglets, "statut": statut})


@ecran
@require_POST
def preparer(request, pk):
    c = _connecteur()
    prop = get_object_or_404(Proposition, pk=pk)
    try:
        sig = services.preparer(prop, par=request.user)
    except ErreurConnecteur as e:
        messages.error(request, str(e))
        return redirect("proposition", pk=pk)
    url_pdf = c.reglage("url_psa").rstrip("/") + reverse("docuseal_pdf", args=[sig.jeton])
    return redirect(c.api().adresse_import(url_pdf, sig.nom_fichier))


@ecran
@require_POST
def envoyer(request, pk):
    c = _connecteur()
    sig = get_object_or_404(Signature, proposition_id=pk)
    try:
        sig = services.envoyer(c, sig, par=request.user)
    except ErreurConnecteur as e:
        Signature.objects.filter(pk=sig.pk).update(erreur=str(e))
        _journaliser(c, "envoi", (_("Envoi en signature : %(nom_document)s") % {"nom_document": sig.nom_document}), request.user, False, str(e))
        messages.error(request, str(e))
        return redirect("proposition", pk=pk)
    _journaliser(c, "envoi", (_("Envoi en signature : %(nom_document)s") % {"nom_document": sig.nom_document}), request.user, True,
                 (_("Demande envoyée à %(signataire_email)s.") % {"signataire_email": sig.signataire_email}))
    messages.success(request, (_("Devis envoyé en signature à %(signataire_nom)s (%(signataire_email)s). Il passera « accepté » dès qu'il sera signé.") % {"signataire_nom": sig.signataire_nom, "signataire_email": sig.signataire_email}))
    return redirect("proposition", pk=pk)


@ecran
@require_POST
def actualiser(request, pk):
    c = _connecteur()
    sig = get_object_or_404(Signature, proposition_id=pk)
    try:
        api = c.api()
        if sig.statut == Signature.Statut.A_IMPORTER:
            modele = services.trouver_modele(api, sig)
            if modele:
                Signature.objects.filter(pk=sig.pk).update(statut=Signature.Statut.PRETE, modele_id=modele["id"])
                messages.success(request, _("Le devis est bien dans Sign : il ne reste qu'à l'envoyer."))
            else:
                messages.info(request, _("Sign n'a pas encore le devis. Avez-vous cliqué sur « Ouvrir » dans Sign ?"))
        elif services.suivre(api, sig):
            messages.success(request, _("Signature mise à jour."))
        else:
            messages.info(request, _("Rien de nouveau dans Sign."))
    except ErreurConnecteur as e:
        messages.error(request, str(e))
    return redirect("proposition", pk=pk)


@ecran
@require_POST
def annuler(request, pk):
    c = _connecteur()
    sig = get_object_or_404(Signature, proposition_id=pk)
    try:
        services.annuler(c, sig)
    except ErreurConnecteur as e:
        messages.error(request, str(e))
        return redirect("proposition", pk=pk)
    _journaliser(c, "annulation", (_("Signature annulée : %(nom_document)s") % {"nom_document": sig.nom_document}), request.user, True,
                 _("Demande retirée dans Sign."))
    messages.success(request, _("Demande de signature annulée. Le lien reçu par le client ne fonctionne plus."))
    return redirect("proposition", pk=pk)


@ecran
def document_signe(request, pk):
    """PDF signé (ou piste d'audit avec ?audit=1), lu dans le dossier Nextcloud du client."""
    from support.stockage import stockage_pieces_jointes

    sig = get_object_or_404(Signature, proposition_id=pk, statut=Signature.Statut.SIGNEE)
    chemin = sig.chemin_audit if request.GET.get("audit") else sig.chemin_nextcloud
    if not chemin:
        raise Http404("PDF signé pas encore déposé.")
    fichier = stockage_pieces_jointes().open(chemin)
    return FileResponse(fichier, content_type="application/pdf", filename=posixpath.basename(chemin))


# --- Adresses lues par Sign, sans connexion ------------------------------------------------------

def pdf_import(request, jeton):
    """PDF du devis téléchargé par Sign au moment de l'import. 404 dès que l'import n'est plus attendu."""
    _connecteur()
    sig, octets = services.pdf_pour_import(jeton)
    if sig is None:
        raise Http404
    reponse = HttpResponse(octets, content_type="application/pdf")
    reponse["Content-Disposition"] = f'attachment; filename="{sig.nom_fichier}"'
    reponse["Cache-Control"] = "no-store"
    reponse["X-Robots-Tag"] = "noindex"
    return reponse


def _soumission_de(evenement):
    """Numéro de la demande Sign dans un événement form.* ou submission.*."""
    donnees = evenement.get("data") or {}
    if str(evenement.get("event_type", "")).startswith("submission."):
        return donnees.get("id")
    return donnees.get("submission_id") or (donnees.get("submission") or {}).get("id")


@csrf_exempt
@require_POST
def webhook(request):
    """Événement envoyé par Sign. Il ne sert que de signal : l'état est relu dans l'API de Sign."""
    c = _connecteur()
    attendu = os.environ.get(c.variable_secret(next(s for s in c.secrets if s.code == "webhook")), "").strip()
    entete = c.reglage("entete_webhook") or "X-Zapram-Secret"
    recu = request.headers.get(entete, "")
    if not attendu or not hmac.compare_digest(recu.encode(), attendu.encode()):
        log.warning("Webhook Sign refusé : secret absent ou faux.")
        return JsonResponse({"erreur": _("secret invalide")}, status=401)
    try:
        evenement = json.loads(request.body or b"{}")
    except ValueError:
        return JsonResponse({"erreur": _("JSON illisible")}, status=400)
    type_evenement = str(evenement.get("event_type", ""))[:50]
    soumission_id = _soumission_de(evenement)
    sig = Signature.objects.filter(soumission_id=soumission_id).first() if soumission_id else None
    if sig is None and not (soumission_id and Signature.objects.filter(
            soumission_id__isnull=True, statut__in=services.ATTENTE_ENVOI).exists()):
        return JsonResponse({"ok": True, "ignore": _("demande inconnue du PSA")})
    journal = JournalSynchro.objects.create(integration=c.integration, action="suivi", origine="evenement",
                                            libelle=(_("Événement %(type_evenement)s") % {"type_evenement": type_evenement}), sens="entrant")
    try:
        api = c.api()
        if sig is None:
            # Demande envoyée depuis l'écran de Sign plutôt que par le PSA : on la rattache à son devis.
            sig = services.adopter_par_demande(api, soumission_id, journal)
            if sig is None:
                journal.delete()
                return JsonResponse({"ok": True, "ignore": _("demande inconnue du PSA")})
        services.suivre(api, sig, journal)
        journal.statut = "partiel" if journal.erreurs else "ok"
        journal.message = journal.message or journal.resume or _("Rien de nouveau.")
    except ErreurConnecteur as e:
        journal.statut, journal.message = "erreur", str(e)
    except Exception as e:  # noqa: BLE001
        log.exception("Webhook Sign")
        journal.statut, journal.message = "erreur", (_("Erreur inattendue : %(name)s.") % {"name": e.__class__.__name__})
    journal.fin = timezone.now()
    journal.save()
    # 200 même en cas d'échec : la synchro de 5 minutes reprendra, inutile que Sign insiste.
    return JsonResponse({"ok": journal.statut != "erreur"})
