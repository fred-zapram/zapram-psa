"""Envoi des devis et des factures au client, depuis la boîte commerciale (ENVOIS_EMAIL).

- SMTP : le compte ENVOIS_SMTP_UTILISATEUR si ENVOIS_SMTP_MOT_DE_PASSE est fourni (secret du serveur,
  valeur de référence dans le coffre), sinon le compte SMTP général du PSA (EMAIL_HOST_USER,
  qui est déjà ENVOIS_EMAIL). Jamais de mot de passe en base ni dans un journal.
- Copie dans le dossier « Envoyés » de la boîte par IMAP (beaucoup d'hébergeurs ne la rangent pas pour
  un envoi SMTP), pour que le mail apparaisse dans la messagerie du commercial comme s'il l'avait envoyé lui-même.
- Devis : PDF du devis (et ses annexes PDF) généré à l'instant ; un brouillon passe « envoyé ».
- Facture : PDF de Pennylane (seule source du numéro et des mentions légales) ; facture émise seulement.
"""
import imaplib
import logging
import time
import urllib.request
from email.utils import getaddresses, make_msgid

from django.conf import settings
from django.core.exceptions import ValidationError
from django.core.mail import EmailMessage, get_connection
from django.db import transaction
from django.utils import timezone

from config.theme import societe_nom
from clients.models import Note
from langues import nombres

from .models import Envoi
from django.utils.formats import date_format
from django.utils.translation import gettext as _
from langues.services import en_langue_documents

log = logging.getLogger(__name__)


# --- Réglages de la boîte d'envoi ----------------------------------------------------------------

def compte_smtp():
    """(utilisateur, mot de passe) du compte qui envoie. Mot de passe vide : connexion par défaut du PSA."""
    if settings.ENVOIS_SMTP_MOT_DE_PASSE:
        return settings.ENVOIS_SMTP_UTILISATEUR, settings.ENVOIS_SMTP_MOT_DE_PASSE
    return settings.EMAIL_HOST_USER, settings.EMAIL_HOST_PASSWORD


def connexion():
    utilisateur, mot_de_passe = compte_smtp()
    if settings.ENVOIS_SMTP_MOT_DE_PASSE:
        return get_connection(username=utilisateur, password=mot_de_passe)
    return get_connection()


def expediteur(user=None):
    """« Prénom Nom · <société> <ENVOIS_EMAIL> », ou le nom réglé dans ENVOIS_NOM."""
    nom = settings.ENVOIS_NOM
    if not nom:
        personne = user.get_full_name().strip() if user is not None else ""
        societe = societe_nom()
        nom = f"{personne} · {societe}" if personne else societe
    nom = nom.replace('"', "").replace("<", "").replace(">", "")
    return f'"{nom}" <{settings.ENVOIS_EMAIL}>' if "," in nom else f"{nom} <{settings.ENVOIS_EMAIL}>"


def etat_reglage():
    """Ce que l'écran d'envoi affiche : adresse, compte SMTP, alerte si rien n'est réglé."""
    utilisateur, mot_de_passe = compte_smtp()
    smtp = settings.EMAIL_BACKEND.endswith("smtp.EmailBackend")
    alerte = ""
    if smtp and not mot_de_passe:
        alerte = (_("Aucun mot de passe SMTP : régler EMAIL_HOST_PASSWORD (ou ENVOIS_SMTP_MOT_DE_PASSE) dans "
                  "les secrets du serveur avant d'envoyer."))
    elif smtp and utilisateur.lower() != settings.ENVOIS_EMAIL.lower():
        alerte = ((_("Le compte SMTP est %(utilisateur)s : %(ENVOIS_EMAIL)s doit y être déclarée comme adresse d'envoi chez votre hébergeur de messagerie, sinon le mail sera refusé.") % {"utilisateur": utilisateur, "ENVOIS_EMAIL": settings.ENVOIS_EMAIL}))
    return {"adresse": settings.ENVOIS_EMAIL, "compte": utilisateur, "alerte": alerte,
            "copie_envoyes": bool(settings.ENVOIS_IMAP_ENVOYES and mot_de_passe and smtp)}


# --- Destinataires et textes ---------------------------------------------------------------------

def destinataire(prop):
    """(prénom ou nom, e-mail) : contact de l'affaire, sinon un contact du client, sinon l'e-mail du client."""
    o = prop.opportunite
    return destinataire_client(o.client, o.contact if o.contact_id else None)


def destinataire_client(client, contact=None):
    candidats = [contact] if contact else []
    candidats += list(client.contacts.exclude(email="").order_by("nom"))
    for c in candidats:
        if c and c.email:
            return (c.prenom, c.email)
    if client.email:
        return ("", client.email)
    return ("", "")


def destinataire_facture(facture):
    """Facture d'un devis : contact de l'affaire ; facture d'interventions : un contact du client."""
    prop = facture.proposition
    return destinataire(prop) if prop is not None else destinataire_client(facture.client)


def _bonjour(nom):
    return (_("Bonjour %(nom)s,") % {"nom": nom}) if nom else _("Bonjour,")


def _signature(user):
    nom = user.get_full_name().strip() if user is not None else ""
    return "\n".join(x for x in (nom, societe_nom(), settings.ENVOIS_EMAIL) if x)


def _euros(montant):
    """Montant en devise principale, au format de la langue active."""
    return nombres.montant(montant, 2)


@en_langue_documents
def message_devis(prop, user=None):
    nom, _x = destinataire(prop)
    objet_devis = prop.objet or prop.opportunite.intitule
    validite = (_(", valable jusqu'au %(validite)s") % {"validite": date_format(prop.validite, "SHORT_DATE_FORMAT")}) if prop.validite else ""
    en_ligne = ""
    sig = getattr(prop, "signature", None)  # signature en ligne (Sign), si elle existe
    if sig is not None and getattr(sig, "soumission_id", None):
        en_ligne = "\n" + _("Vous avez aussi reçu un lien pour le signer en ligne, sans créer de compte.") + "\n"
    corps = (f"{_bonjour(nom)}\n\n"
             + _("Veuillez trouver ci-joint notre devis %(numero)s : %(objet)s%(validite)s.")
             % {"numero": prop.numero, "objet": objet_devis, "validite": validite} + "\n"
             + f"{en_ligne}\n"
             + _("Pour l'accepter, il suffit de nous le renvoyer daté et signé avec la mention « Bon pour accord », "
                 "ou de répondre simplement à ce message.") + "\n\n"
             + _("Je reste à votre disposition pour en parler.") + "\n\n"
             + _("Bien cordialement,") + f"\n{_signature(user)}")
    return (_("Devis %(numero)s : %(objet)s") % {"numero": prop.numero, "objet": objet_devis})[:200], corps


@en_langue_documents
def message_facture(facture, user=None):
    prop = facture.proposition
    nom, _x = destinataire_facture(facture)
    numero = facture.numero or facture.reference
    if facture.est_avoir:
        origine = facture.facture_origine
        cite = (_(" sur la facture n° %(numero)s") % {"numero": origine.numero}) if origine and origine.numero else ""
        objet = (_("Avoir n° %(numero)s") % {"numero": numero})
        detail = _("Veuillez trouver ci-joint notre avoir n° %(numero)s du %(date)s%(cite)s, "
                   "d'un montant de %(montant)s TTC.") % {
            "numero": numero, "date": date_format(facture.date, "SHORT_DATE_FORMAT"), "cite": cite,
            "montant": _euros(abs(facture.total_ttc))} + "\n"
    else:
        libelle = facture.get_genre_display()
        libelle = _("facture") if prop is None else libelle[0].lower() + libelle[1:]
        objet = (_("Facture n° %(numero)s") % {"numero": numero})
        origine = (_("devis %(numero)s") % {"numero": prop.numero}) if prop else (facture.objet or _("interventions")).lower()
        detail = _("Veuillez trouver ci-joint notre %(libelle)s n° %(numero)s du %(date)s (%(origine)s), "
                   "d'un montant de %(montant)s TTC, à régler au plus tard le %(echeance)s.") % {
            "libelle": libelle, "numero": numero, "date": date_format(facture.date, "SHORT_DATE_FORMAT"),
            "origine": origine, "montant": _euros(facture.total_ttc),
            "echeance": date_format(facture.echeance, "SHORT_DATE_FORMAT")} + "\n"
    if facture.objet:
        objet += f" : {facture.objet}"
    corps = (f"{_bonjour(nom)}\n\n{detail}\n"
             + _("Pour toute question, il suffit de répondre à ce message.") + "\n\n"
             + _("Bien cordialement,") + f"\n{_signature(user)}")
    return objet[:200], corps


# --- Pièces jointes ------------------------------------------------------------------------------

@en_langue_documents
def pieces_devis(prop, avec_annexes=True):
    """[(nom, octets, type)] : le devis, puis ses annexes PDF (proposition commerciale, pièces Nextcloud)."""
    from commercial.pdf import annexes, pdf_devis
    pieces = [((_("Devis %(numero)s v%(version)s.pdf") % {"numero": prop.numero, "version": prop.version}), pdf_devis(prop), "application/pdf")]
    if avec_annexes:
        try:
            for nom, octets in annexes(prop):
                nom = nom if nom.lower().endswith(".pdf") else f"{nom}.pdf"
                pieces.append((nom, bytes(octets), "application/pdf"))
        except Exception as e:  # noqa: BLE001 — Nextcloud absent : on le dit plutôt que d'envoyer sans
            raise ValidationError((_("Annexes illisibles (%(e)s). Décocher « Joindre les annexes » ou réessayer.") % {"e": e}))
    return pieces


def document_pennylane(facture):
    if not facture.pennylane_id:
        return None
    from integrations_pennylane.models import Document
    return Document.objects.filter(genre=Document.Genre.FACTURE, pennylane_id=facture.pennylane_id).first()


def raison_facture_non_envoyable(facture):
    """Texte qui dit pourquoi la facture ne peut pas partir ; vide si elle peut."""
    if facture.statut != facture.Statut.EMISE:
        return (_("Seule une facture émise (numérotée par Pennylane) s'envoie au client : l'émettre d'abord."))
    if document_pennylane(facture) is None:
        return _("Le PDF de Pennylane n'est pas encore connu : lancer la synchronisation Pennylane, puis réessayer.")
    return ""


def _telecharger(url):
    """Point d'entrée réseau unique (remplacé dans les tests)."""
    with urllib.request.urlopen(url, timeout=30) as reponse:  # noqa: S310 — adresse https de Pennylane
        return reponse.read()


def pieces_facture(facture):
    from integrations.base import ErreurConnecteur
    from integrations.registre import actif
    from integrations_pennylane.services import lien_pdf
    raison = raison_facture_non_envoyable(facture)
    if raison:
        raise ValidationError(raison)
    c = actif("pennylane")
    if c is None:
        raise ValidationError(_("Pennylane n'est pas activé : le PDF de la facture n'est pas joignable."))
    try:
        octets = _telecharger(lien_pdf(c.api(), document_pennylane(facture)))
    except ErreurConnecteur as e:
        raise ValidationError(str(e))
    except Exception as e:  # noqa: BLE001
        raise ValidationError((_("PDF de Pennylane impossible à télécharger : %(e)s") % {"e": e}))
    if not octets.startswith(b"%PDF"):
        raise ValidationError(_("Pennylane n'a pas renvoyé un PDF : réessayer dans un instant."))
    nom = _("Avoir") if facture.est_avoir else _("Facture")
    return [(f"{nom} {facture.numero or facture.reference}.pdf", octets, "application/pdf")]


# --- Envoi ---------------------------------------------------------------------------------------

def adresses(texte):
    return [a for _, a in getaddresses([texte or ""]) if a]


def _copier_dans_envoyes(mail):
    """Range une copie du mail dans le dossier « Envoyés » de la boîte (IMAP). Renvoie True si c'est fait."""
    utilisateur, mot_de_passe = compte_smtp()
    if not (settings.ENVOIS_IMAP_ENVOYES and mot_de_passe
            and settings.EMAIL_BACKEND.endswith("smtp.EmailBackend")):
        return False
    try:
        with imaplib.IMAP4_SSL(settings.ENVOIS_IMAP_HOTE, timeout=20) as imap:
            imap.login(utilisateur, mot_de_passe)
            statut, _ = imap.append(settings.ENVOIS_IMAP_ENVOYES, r"(\Seen)",
                                    imaplib.Time2Internaldate(time.time()), mail.message().as_bytes())
        return statut == "OK"
    except Exception:  # noqa: BLE001 — le mail est parti : la copie manquante ne doit rien bloquer
        log.exception("Copie dans « %s » impossible", settings.ENVOIS_IMAP_ENVOYES)
        return False


def envoyer(*, genre, client, a, objet, corps, pieces, copie="", user=None, proposition=None, facture=None):
    """Envoie le mail et garde la trace (réussie ou non). Renvoie l'Envoi ; lève ValidationError si échec."""
    destinataires, en_copie = adresses(a), adresses(copie)
    if not destinataires:
        raise ValidationError(_("Indiquer au moins un destinataire."))
    de = expediteur(user)
    domaine = settings.ENVOIS_EMAIL.split("@")[-1]
    mail = EmailMessage(objet, corps, de, destinataires, cc=en_copie, connection=connexion(),
                        reply_to=[settings.ENVOIS_EMAIL],
                        headers={"Message-ID": make_msgid(domain=domaine)})
    for nom, octets, type_mime in pieces:
        mail.attach(nom, octets, type_mime)
    trace = Envoi(genre=genre, client=client, proposition=proposition, facture=facture, expediteur=de,
                  destinataires=", ".join(destinataires), copie=", ".join(en_copie), objet=objet, corps=corps,
                  pieces=[{"nom": n, "octets": len(o)} for n, o, _x in pieces], par=user,
                  message_id=mail.extra_headers["Message-ID"])
    try:
        mail.send()
    except Exception as e:  # noqa: BLE001 — SMTP refusé ou injoignable : on le note et on le dit
        log.warning("Envoi « %s » impossible : %s", objet, e)
        trace.statut, trace.erreur = Envoi.Statut.ECHEC, str(e)[:1000]
        trace.save()
        raise ValidationError((_("Le mail n'est pas parti : %(e)s") % {"e": e}))
    trace.copie_envoyes = _copier_dans_envoyes(mail)
    trace.save()
    return trace


def _noter(client, texte, user):
    Note.objects.create(client=client, date=timezone.localdate(), type=Note.Type.MAIL, texte=texte, auteur=user)


@en_langue_documents
@transaction.atomic
def apres_envoi_devis(prop, trace, user=None):
    """Devis brouillon → « envoyé » (relance programmée) ; trace dans l'historique du client."""
    from commercial.models import Proposition
    from commercial.services import marquer_envoyee
    if prop.statut == Proposition.Statut.BROUILLON:
        marquer_envoyee(prop)
    _noter(prop.opportunite.client, (_("Devis %(numero)s envoyé par e-mail à %(destinataires)s.") % {"numero": prop.numero, "destinataires": trace.destinataires}), user)


@en_langue_documents
def apres_envoi_facture(facture, trace, user=None):
    _noter(facture.client, ((_("Avoir n° %(numero)s envoyé par e-mail à %(destinataires)s.") if facture.est_avoir
                             else _("Facture n° %(numero)s envoyée par e-mail à %(destinataires)s."))
                            % {"numero": facture.numero or facture.reference, "destinataires": trace.destinataires}), user)
