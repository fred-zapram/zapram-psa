"""Parcours de signature d'un devis dans Sign (Docuseal, édition libre).

1. ``preparer`` : le PSA fige le PDF du devis (et ses annexes) et donne l'adresse d'import dans Sign.
   L'utilisateur clique « Ouvrir » dans Docuseal : Docuseal télécharge le PDF depuis une adresse
   temporaire du PSA et crée un modèle dont les zones (signature, date, nom) viennent des champs du PDF.
2. ``envoyer`` : le PSA retrouve ce modèle, l'ajuste (rôle « Client », champ date) et crée la demande de
   signature par l'API ; Docuseal envoie l'e-mail au client. Le devis passe « envoyé ».
3. ``suivre`` : à chaque événement reçu (webhook) et toutes les 5 minutes (synchro de secours), le PSA lit
   l'état de la demande. Signée : PDF signé et piste d'audit dans le dossier Nextcloud du client, devis
   accepté, affaire gagnée, puis signal ``commercial.signaux.devis_signe``.
"""
import hashlib
import logging
from datetime import datetime, time, timedelta

from django.conf import settings
from django.core.files.base import ContentFile
from django.db import transaction
from django.utils import timezone
from django.utils.dateparse import parse_datetime
from django.utils.text import get_valid_filename

import fichiers
from commercial.models import Activite, Proposition
from commercial.pdf import CHAMP_DATE, CHAMP_NOM, CHAMP_SIGNATURE, html_devis, pdf_a_signer
from commercial.services import marquer_acceptee, marquer_envoyee
from commercial.signaux import devis_signe
from integrations.base import ErreurConnecteur

from .models import Signature
from django.utils.translation import gettext as _

log = logging.getLogger("integrations")

ROLE = "Client"
# Durée pendant laquelle Sign peut télécharger le PDF après « Préparer ».
DUREE_IMPORT = timedelta(hours=2)


# --- Outils ------------------------------------------------------------------------------------

def nom_document(prop):
    return get_valid_filename(f"Devis {prop.numero} v{prop.version}").replace("_", " ")


def empreinte(prop):
    """Empreinte du contenu du devis : refuse d'envoyer un modèle importé avant une modification."""
    return hashlib.sha256(html_devis(prop, pour_signature=True).encode()).hexdigest()


def signataire(prop):
    """(nom, e-mail, qualité) du signataire : contact de l'affaire, sinon contact du client, sinon e-mail du client."""
    o = prop.opportunite
    candidats = [o.contact] if o.contact_id else []
    candidats += list(o.client.contacts.exclude(email="").order_by("nom"))
    for c in candidats:
        if c and c.email:
            return (f"{c.prenom} {c.nom}".strip(), c.email, c.role)
    if o.client.email:
        return (o.client.nom, o.client.email, "")
    return None


def _fin_de_validite(prop):
    tz = timezone.get_default_timezone()
    return timezone.make_aware(datetime.combine(prop.validite, time(23, 59, 59)), tz)


def _date(valeur):
    return parse_datetime(valeur) if isinstance(valeur, str) and valeur else None


# --- 1. Préparer -------------------------------------------------------------------------------

@transaction.atomic
def preparer(prop, par=None):
    """Fige le PDF à signer et renvoie la Signature (statut « à importer »). Lève ErreurConnecteur."""
    prop = Proposition.objects.select_for_update().get(pk=prop.pk)
    if not prop.lignes.exists():
        raise ErreurConnecteur(_("Le devis n'a aucune ligne : rien à signer."))
    if prop.statut not in (Proposition.Statut.BROUILLON, Proposition.Statut.ENVOYEE):
        raise ErreurConnecteur((_("Un devis « %(statut)s » ne part plus en signature : créer une nouvelle version.") % {"statut": prop.get_statut_display().lower()}))
    if prop.validite and prop.validite < timezone.localdate():
        raise ErreurConnecteur(_("La date de validité du devis est dépassée : la repousser avant l'envoi."))
    if signataire(prop) is None:
        raise ErreurConnecteur(_("Aucune adresse e-mail pour le client : renseigner le contact de l'affaire."))
    sig = Signature.objects.filter(proposition=prop).first()
    if sig and sig.statut in (Signature.Statut.ENVOYEE, Signature.Statut.OUVERTE):
        raise ErreurConnecteur(_("Ce devis est déjà chez le client pour signature : annuler la demande d'abord."))
    if sig and sig.statut == Signature.Statut.SIGNEE:
        raise ErreurConnecteur(_("Ce devis est déjà signé."))
    # Vérifie dès maintenant que le PDF (et les annexes) se fabriquent : sinon Sign afficherait une erreur muette.
    try:
        _x, annexes = pdf_a_signer(prop)
    except ErreurConnecteur:
        raise
    except Exception as e:  # noqa: BLE001
        log.exception("PDF du devis %s", prop.numero)
        raise ErreurConnecteur((_("Le PDF du devis n'a pas pu être fabriqué (%(e)s).") % {"e": e})) from e
    sig = sig or Signature(proposition=prop)
    sig.nouveau_jeton()
    sig.statut = Signature.Statut.A_IMPORTER
    sig.nom_document = nom_document(prop)
    sig.annexes = annexes
    sig.modele_id = sig.soumission_id = None
    sig.envoyee_le = sig.ouverte_le = sig.refusee_le = None
    sig.motif_refus = sig.erreur = ""
    sig.par = par
    sig.empreinte = empreinte(prop)
    sig.save()
    Signature.objects.filter(pk=sig.pk).update(preparee_le=timezone.now())
    sig.refresh_from_db()
    return sig


def pdf_pour_import(jeton):
    """PDF servi à Sign à l'adresse temporaire. None si le jeton n'est pas (ou plus) valable."""
    sig = (Signature.objects.select_related("proposition__opportunite__client")
           .filter(jeton=jeton, statut=Signature.Statut.A_IMPORTER).first())
    if sig is None or timezone.now() - sig.preparee_le > DUREE_IMPORT:
        return None, None
    octets, _ = pdf_a_signer(sig.proposition)
    return sig, octets


# --- 2. Envoyer --------------------------------------------------------------------------------

def trouver_modele(api, sig):
    """Modèle Sign créé par l'import du PDF de cette signature (le plus récent portant son nom), ou None."""
    candidats = [m for m in api.modeles(q=sig.nom_document)
                 if m.get("name") == sig.nom_document and not m.get("archived_at")
                 and (_date(m.get("created_at")) or sig.preparee_le) >= sig.preparee_le - timedelta(minutes=1)]
    if not candidats:
        return None
    return max(candidats, key=lambda m: m.get("id") or 0)


def ajuster_modele(api, sig, modele):
    """Rôle « Client », champs obligatoires, date au format français, référence vers le PSA."""
    champs = []
    for champ in modele.get("fields") or []:
        champ = dict(champ)
        if champ.get("name") == CHAMP_SIGNATURE:
            champ.update(type="signature", required=True)
        elif champ.get("name") == CHAMP_DATE:
            # Rempli par Sign avec la date du jour au moment de la signature : une étape de moins pour le client.
            champ.update(type="date", required=False, readonly=True, default_value="{{date}}",
                         preferences={**(champ.get("preferences") or {}), "format": "DD/MM/YYYY"})
        elif champ.get("name") == CHAMP_NOM:
            champ.update(type="text", required=True)
        champs.append(champ)
    if not any(c.get("type") == "signature" for c in champs):
        raise ErreurConnecteur(_("Sign n'a pas trouvé la zone de signature dans le PDF importé : ouvrir le modèle "
                               "dans Sign et y placer un champ « Signature » pour le client."))
    corps = {"roles": [ROLE], "external_id": f"psa-devis-{sig.proposition_id}-{sig.pk}", "fields": champs}
    api.modifier_modele(modele["id"], corps)


def message_client(sig, nom):
    prop = sig.proposition
    objet = f"Devis {prop.numero} à signer : {prop.objet or prop.opportunite.intitule}"[:200]
    annexes = ""
    if sig.annexes:
        annexes = "\n\nLe document comprend aussi : " + ", ".join(sig.annexes) + "."
    corps = (f"Bonjour {nom},\n\n"
             f"Vous trouverez ci-dessous le devis {prop.numero} de {settings.DEVIS_EMETTEUR['nom']}, "
             f"valable jusqu'au {prop.validite:%d/%m/%Y}.{annexes}\n\n"
             "Pour l'accepter, il suffit de le relire et de le signer en ligne, sans créer de compte :\n"
             "{{submitter.link}}\n\n"
             "Une copie signée vous sera envoyée automatiquement. Pour toute question, répondez simplement "
             "à ce message.\n\n"
             f"Bien cordialement,\n{settings.DEVIS_EMETTEUR['nom']}")
    return {"subject": objet, "body": corps}


@transaction.atomic
def envoyer(connecteur, sig, par=None):
    """Crée la demande de signature dans Sign et passe le devis « envoyé ». Lève ErreurConnecteur."""
    sig = Signature.objects.select_for_update().select_related("proposition__opportunite").get(pk=sig.pk)
    prop = sig.proposition
    if sig.statut not in (Signature.Statut.A_IMPORTER, Signature.Statut.PRETE):
        raise ErreurConnecteur((_("Signature « %(statut)s » : rien à envoyer.") % {"statut": sig.get_statut_display().lower()}))
    if empreinte(prop) != sig.empreinte:
        raise ErreurConnecteur(_("Le devis a changé depuis sa préparation : cliquer de nouveau sur "
                               "« Préparer dans Sign » pour importer la bonne version."))
    if prop.validite < timezone.localdate():
        raise ErreurConnecteur(_("La date de validité du devis est dépassée."))
    personne = signataire(prop)
    if personne is None:
        raise ErreurConnecteur(_("Aucune adresse e-mail pour le client."))
    nom, email, qualite = personne
    api = connecteur.api()
    modele = api.modele(sig.modele_id) if sig.modele_id else trouver_modele(api, sig)
    if not modele:
        raise ErreurConnecteur(_("Sign n'a pas encore le devis : cliquer sur « Préparer dans Sign », puis "
                               "« Ouvrir » dans la page de Sign, et revenir ici."))
    ajuster_modele(api, sig, modele)
    corps = {
        "template_id": modele["id"],
        "send_email": True,
        "order": "preserved",
        "expire_at": _fin_de_validite(prop).isoformat(),
        "message": message_client(sig, nom),
        "submitters": [{
            "role": ROLE, "email": email, "name": nom,
            "external_id": f"psa-signature-{sig.pk}",
            "values": {CHAMP_NOM: ", ".join(filter(None, [nom, qualite]))},
        }],
    }
    if connecteur.reglage("repondre_a"):
        corps["reply_to"] = connecteur.reglage("repondre_a")
    if connecteur.reglage("copie_signee"):
        corps["bcc_completed"] = connecteur.reglage("copie_signee")
    reponse = api.creer_soumission(corps)
    premier = (reponse[0] if isinstance(reponse, list) and reponse else
               (reponse.get("submitters") or [{}])[0] if isinstance(reponse, dict) else {})
    soumission_id = premier.get("submission_id") or (reponse.get("id") if isinstance(reponse, dict) else None)
    if not soumission_id:
        raise ErreurConnecteur(_("Sign n'a pas renvoyé le numéro de la demande de signature."))
    sig.modele_id = modele["id"]
    sig.soumission_id = soumission_id
    sig.signataire_nom, sig.signataire_email = nom, email
    sig.statut = Signature.Statut.ENVOYEE
    sig.envoyee_le = timezone.now()
    sig.erreur = ""
    sig.par = par or sig.par
    sig.save()
    if prop.statut == Proposition.Statut.BROUILLON:
        marquer_envoyee(prop)
    return sig


def annuler(connecteur, sig):
    """Retire la demande de signature (archivée dans Sign). Le devis reste « envoyé »."""
    if sig.soumission_id and sig.statut in (Signature.Statut.ENVOYEE, Signature.Statut.OUVERTE):
        connecteur.api().archiver_soumission(sig.soumission_id)
    Signature.objects.filter(pk=sig.pk).update(statut=Signature.Statut.ANNULEE, modifiee_le=timezone.now())


# --- 3. Suivre ---------------------------------------------------------------------------------

ATTENTE_ENVOI = (Signature.Statut.A_IMPORTER, Signature.Statut.PRETE)


def _adopter(sig, donnees, journal=None):
    """Rattache à la signature une demande créée directement dans Sign (bouton « Envoyer » de Sign).

    Le devis passe « envoyé » comme avec le bouton du PSA, puis le suivi normal reprend.
    Renvoie la signature à jour, ou None si elle n'attendait plus d'envoi.
    """
    with transaction.atomic():
        sig = Signature.objects.select_for_update().select_related("proposition__opportunite").get(pk=sig.pk)
        if sig.soumission_id or sig.statut not in ATTENTE_ENVOI:
            return None
        personne = next(iter(donnees.get("submitters") or []), {})
        sig.soumission_id = donnees["id"]
        sig.modele_id = sig.modele_id or (donnees.get("template") or {}).get("id")
        sig.statut = Signature.Statut.ENVOYEE
        sig.envoyee_le = _date(donnees.get("created_at")) or timezone.now()
        sig.signataire_nom = (personne.get("name") or sig.signataire_nom or "")[:200]
        sig.signataire_email = personne.get("email") or sig.signataire_email
        sig.erreur = ""
        sig.save()
        if sig.proposition.statut == Proposition.Statut.BROUILLON:
            marquer_envoyee(sig.proposition)
    _note(journal, (_("%(nom_document)s : demande envoyée depuis Sign, reprise par le PSA.") % {"nom_document": sig.nom_document}))
    return sig


def adopter_par_modele(api, sig, journal=None):
    """Signature prête mais jamais envoyée par le PSA : cherche une demande faite dans Sign sur son modèle."""
    if sig.soumission_id or not sig.modele_id or sig.statut not in ATTENTE_ENVOI:
        return None
    demandes = [d for d in api.soumissions(sig.modele_id)
                if d.get("id") and not d.get("archived_at")
                and ((d.get("template") or {}).get("id") in (None, sig.modele_id))]
    if not demandes:
        return None
    return _adopter(sig, max(demandes, key=lambda d: d["id"]), journal)


def adopter_par_demande(api, soumission_id, journal=None):
    """Événement Sign sur une demande inconnue : la rattache au devis dont elle reprend le modèle."""
    donnees = api.soumission(soumission_id)
    modele = donnees.get("template") or {}
    if not donnees.get("id") or not modele.get("id"):
        return None
    attente = Signature.objects.filter(soumission_id__isnull=True, statut__in=ATTENTE_ENVOI)
    sig = (attente.filter(modele_id=modele["id"]).first()
           or (attente.filter(modele_id__isnull=True, nom_document=modele.get("name")).first()
               if modele.get("name") else None))
    return _adopter(sig, donnees, journal) if sig else None


def _relance(sig, objet):
    o = sig.proposition.opportunite
    Activite.objects.create(type=Activite.Type.APPEL, objet=objet[:200], echeance=timezone.localdate(),
                            client=o.client, opportunite=o, responsable=o.responsable or sig.par)


def suivre(api, sig, journal=None):
    """Lit la demande dans Sign et met le PSA à jour. Renvoie True si quelque chose a changé."""
    if not sig.soumission_id:
        return False
    if sig.statut == Signature.Statut.SIGNEE:
        if not sig.chemin_nextcloud:  # dépôt raté au premier passage : on réessaie
            donnees = api.soumission(sig.soumission_id)
            return _deposer(api, sig, donnees, journal)
        return False
    donnees = api.soumission(sig.soumission_id)
    statut = donnees.get("status")
    personne = next(iter(donnees.get("submitters") or []), {})
    if statut == "completed":
        return finaliser(api, sig, donnees, journal)
    if donnees.get("archived_at") and sig.statut != Signature.Statut.ANNULEE:
        Signature.objects.filter(pk=sig.pk).update(statut=Signature.Statut.ANNULEE, modifiee_le=timezone.now())
        _note(journal, (_("%(nom_document)s : demande retirée dans Sign.") % {"nom_document": sig.nom_document}))
        return True
    if statut == "declined" and sig.statut != Signature.Statut.REFUSEE:
        motif = _motif_refus(donnees)
        sig.statut, sig.refusee_le, sig.motif_refus = (Signature.Statut.REFUSEE,
                                                      _date(personne.get("declined_at")) or timezone.now(), motif)
        sig.save()
        _relance(sig, (_("Signature refusée : %(nom_document)s") % {"nom_document": sig.nom_document}) + (f" ({motif})" if motif else ""))
        _note(journal, (_("%(nom_document)s : signature refusée par le client.") % {"nom_document": sig.nom_document}))
        return True
    if statut == "expired" and sig.statut != Signature.Statut.EXPIREE:
        Signature.objects.filter(pk=sig.pk).update(statut=Signature.Statut.EXPIREE, modifiee_le=timezone.now())
        _relance(sig, (_("Devis non signé avant expiration : %(nom_document)s") % {"nom_document": sig.nom_document}))
        _note(journal, (_("%(nom_document)s : expiré sans signature.") % {"nom_document": sig.nom_document}))
        return True
    if personne.get("opened_at") and sig.statut == Signature.Statut.ENVOYEE:
        sig.statut, sig.ouverte_le = Signature.Statut.OUVERTE, _date(personne["opened_at"])
        sig.save(update_fields=["statut", "ouverte_le", "modifiee_le"])
        _note(journal, (_("%(nom_document)s : ouvert par le client.") % {"nom_document": sig.nom_document}))
        return True
    return False


def _motif_refus(donnees):
    for e in donnees.get("submission_events") or []:
        if e.get("event_type") == "decline_form":
            return ((e.get("data") or {}).get("reason") or "")[:500]
    return ""


def _note(journal, message):
    if journal is not None:
        journal.note(message)
        journal.maj()


def finaliser(api, sig, donnees, journal=None):
    """Devis signé : signataire, PDF dans Nextcloud, devis accepté, affaire gagnée, signal devis_signe."""
    with transaction.atomic():
        sig = Signature.objects.select_for_update().select_related("proposition").get(pk=sig.pk)
        if sig.statut == Signature.Statut.SIGNEE:
            return False
        personne = next(iter(donnees.get("submitters") or []), {})
        valeurs = {v.get("field"): v.get("value") for v in personne.get("values") or []}
        sig.statut = Signature.Statut.SIGNEE
        sig.signee_le = _date(donnees.get("completed_at")) or _date(personne.get("completed_at")) or timezone.now()
        sig.signataire_nom = (valeurs.get(CHAMP_NOM) or personne.get("name") or sig.signataire_nom or "")[:200]
        sig.signataire_email = personne.get("email") or sig.signataire_email
        sig.save()
        prop = sig.proposition
        if prop.statut != Proposition.Statut.ACCEPTEE:
            marquer_acceptee(prop)
    _note(journal, (_("%(nom_document)s : signé par %(valeur)s.") % {"nom_document": sig.nom_document, "valeur": sig.signataire_nom or sig.signataire_email}))
    _deposer(api, sig, donnees, journal)
    for receiver, resultat in devis_signe.send_robust(sender=Proposition, proposition=sig.proposition,
                                                       signature=sig):
        if isinstance(resultat, Exception):
            log.error("devis_signe : %s a échoué : %r", receiver, resultat)
            if journal is not None:
                journal.erreur(f"Suite de la signature en échec ({getattr(receiver, '__name__', receiver)}) : "
                               f"{resultat}")
    return True


def dossier_devis(client):
    base = (client.dossier_nextcloud or f"{settings.NEXTCLOUD_RACINE_CLIENTS}/_A QUALIFIER").rstrip("/")
    return f"{base}/Devis"


def _deposer(api, sig, donnees, journal=None):
    """PDF signé et piste d'audit dans <dossier client>/Devis/. Erreur gardée sur la signature, réessayée ensuite."""
    from support.stockage import stockage_pieces_jointes

    url_pdf = donnees.get("combined_document_url") or next(
        (d.get("url") for d in donnees.get("documents") or [] if d.get("url")), None)
    if not url_pdf:
        Signature.objects.filter(pk=sig.pk).update(erreur=_("Sign n'a pas encore fourni le PDF signé."))
        return False
    stockage = stockage_pieces_jointes()
    dossier = dossier_devis(sig.proposition.opportunite.client)
    try:
        chemin = stockage.save(f"{dossier}/{sig.nom_document} - signé.pdf", ContentFile(api.telecharger(url_pdf)))
        audit = ""
        if donnees.get("audit_log_url"):
            audit = stockage.save(f"{dossier}/{sig.nom_document} - piste d'audit.pdf",
                                  ContentFile(api.telecharger(donnees["audit_log_url"])))
    except Exception as e:  # noqa: BLE001 : la signature reste acquise, le dépôt sera retenté
        log.exception("Dépôt du devis signé %s", sig.nom_document)
        message = _("PDF signé non déposé dans %(serveur)s (%(e)s) : nouvel essai à la prochaine synchro.") % {"serveur": fichiers.nom_serveur(), "e": e}
        Signature.objects.filter(pk=sig.pk).update(erreur=message)
        if journal is not None:
            journal.erreur(f"{sig.nom_document} : {message}")
        return False
    Signature.objects.filter(pk=sig.pk).update(chemin_nextcloud=chemin, chemin_audit=audit, erreur="")
    sig.chemin_nextcloud, sig.chemin_audit, sig.erreur = chemin, audit, ""
    _note(journal, (_("%(nom_document)s : PDF signé déposé dans %(chemin)s.") % {"nom_document": sig.nom_document, "chemin": chemin}))
    return True


def synchroniser(connecteur, journal):
    """Synchro de secours (toutes les 5 min) : modèles importés, demandes en cours, dépôts à refaire."""
    api = connecteur.api()
    a_suivre = Signature.objects.select_related("proposition__opportunite__client").filter(
        statut__in=[Signature.Statut.A_IMPORTER, Signature.Statut.PRETE, Signature.Statut.ENVOYEE,
                    Signature.Statut.OUVERTE, Signature.Statut.SIGNEE]).exclude(statut=Signature.Statut.SIGNEE, chemin_nextcloud__gt="")
    for sig in a_suivre:
        try:
            if sig.statut == Signature.Statut.A_IMPORTER:
                if timezone.now() - sig.preparee_le > timedelta(days=7):
                    journal.ignore()
                    continue
                modele = trouver_modele(api, sig)
                if modele:
                    Signature.objects.filter(pk=sig.pk).update(statut=Signature.Statut.PRETE, modele_id=modele["id"])
                    _note(journal, (_("%(nom_document)s : importé dans Sign, prêt à envoyer.") % {"nom_document": sig.nom_document}))
                    sig.statut, sig.modele_id = Signature.Statut.PRETE, modele["id"]
                    if (adopte := adopter_par_modele(api, sig, journal)):
                        suivre(api, adopte, journal)
                else:
                    journal.ignore()
            elif sig.statut == Signature.Statut.PRETE:
                if (adopte := adopter_par_modele(api, sig, journal)):
                    suivre(api, adopte, journal)
                else:
                    journal.ignore()
            elif not suivre(api, sig, journal):
                journal.ignore()
        except ErreurConnecteur as e:
            journal.erreur(f"{sig.nom_document} : {e}")
