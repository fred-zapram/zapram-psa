"""Mails envoyés par le support. Le n° [ASK-0001] dans l'objet rattache les réponses au ticket."""
import logging
from email.utils import make_msgid

from django.conf import settings
from django.core.mail import EmailMessage
from django.template.loader import render_to_string
from django.utils.translation import gettext as _
from langues.services import en_langue_documents

log = logging.getLogger(__name__)


def _envoyer(sujet, gabarit, contexte, destinataires, en_tetes=None, pieces=()):
    destinataires = [d for d in destinataires if d]
    if not destinataires:
        return None
    contexte = {"portail": settings.SUPPORT_PORTAIL_URL, "crm": settings.SUPPORT_CRM_URL,
                "societe": settings.PSA_SOCIETE_NOM, **contexte}
    corps = render_to_string(f"support/mails/{gabarit}.txt", contexte)
    message_id = make_msgid(domain=settings.SUPPORT_EMAIL.split("@")[-1])
    mail = EmailMessage(sujet, corps, settings.SUPPORT_FROM_EMAIL, destinataires,
                        reply_to=[settings.SUPPORT_EMAIL],
                        headers={"Message-ID": message_id, "Auto-Submitted": "auto-generated"
                                 if gabarit != "reponse" else "no", **(en_tetes or {})})
    for nom, contenu, type_mime in pieces:
        mail.attach(nom, contenu, type_mime)
    try:
        mail.send()
    except Exception:  # noqa: BLE001 — un mail en échec ne doit pas bloquer le ticket
        log.exception("Envoi du mail « %s » impossible", sujet)
        return None
    return message_id


def objet(ticket, texte=None):
    return f"[{ticket.reference}] {texte or ticket.sujet}"


def _fil(ticket):
    """En-têtes pour que le client de messagerie range le mail dans la même conversation."""
    premier = ticket.messages.exclude(message_id="").order_by("cree_le").first()
    if not premier:
        return {}
    return {"In-Reply-To": premier.message_id, "References": premier.message_id}


@en_langue_documents
def accuse_reception(ticket):
    return _envoyer(objet(ticket, (_("Demande reçue : %(sujet)s") % {"sujet": ticket.sujet})), "accuse_reception",
                    {"ticket": ticket}, [ticket.email_contact], _fil(ticket))


@en_langue_documents
def reponse(message):
    ticket = message.ticket
    pieces = []
    for pj in message.pieces_jointes.all():
        try:
            with pj.fichier.open("rb") as f:
                pieces.append((pj.nom, f.read(), pj.type_mime or None))
        except Exception:  # noqa: BLE001
            log.exception("Pièce jointe %s illisible", pj.pk)
    return _envoyer(objet(ticket), "reponse", {"ticket": ticket, "message": message},
                    [ticket.email_contact], _fil(ticket), pieces)


@en_langue_documents
def resolution(ticket):
    return _envoyer(objet(ticket, (_("Demande résolue : %(sujet)s") % {"sujet": ticket.sujet})), "resolution",
                    {"ticket": ticket}, [ticket.email_contact], _fil(ticket))


@en_langue_documents
def relance(ticket):
    return _envoyer(objet(ticket, (_("Avez-vous pu avancer ? %(sujet)s") % {"sujet": ticket.sujet})), "relance",
                    {"ticket": ticket}, [ticket.email_contact], _fil(ticket))


def _equipe(ticket):
    """L'assigné et les autres intervenants ; à défaut, l'adresse de notification du support."""
    adresses = [u.email for u in ticket.equipe() if u.email and u.is_active]
    return list(dict.fromkeys(adresses)) or settings.SUPPORT_NOTIFIER


@en_langue_documents
def nouveau_ticket_equipe(ticket):
    return _envoyer((_("Nouveau ticket %(reference)s : %(sujet)s") % {"reference": ticket.reference, "sujet": ticket.sujet}), "equipe_nouveau",
                    {"ticket": ticket}, _equipe(ticket))


@en_langue_documents
def message_client_equipe(message):
    t = message.ticket
    return _envoyer((_("%(reference)s : le client a répondu") % {"reference": t.reference}), "equipe_message", {"ticket": t, "message": message},
                    _equipe(t))


@en_langue_documents
def alerte_sla(ticket):
    return _envoyer((_("SLA %(reference)s : échéance proche ou dépassée") % {"reference": ticket.reference}), "equipe_sla", {"ticket": ticket},
                    _equipe(ticket))


@en_langue_documents
def escalade(ticket, motif, auteur=None):
    """Prévient le niveau 2 qu'un ticket lui est transmis."""
    if not (ticket.assigne and ticket.assigne.email):
        return None
    return _envoyer((_("%(reference)s escaladé au niveau 2 : %(sujet)s") % {"reference": ticket.reference, "sujet": ticket.sujet}), "equipe_escalade",
                    {"ticket": ticket, "motif": motif, "auteur": auteur}, [ticket.assigne.email])


@en_langue_documents
def affaire_commercial(ticket, affaire, auteur=None):
    """Prévient le commercial qu'une demande de changement lui est confiée."""
    if not (affaire.responsable and affaire.responsable.email):
        return None
    return _envoyer((_("Nouvelle affaire depuis %(reference)s : %(sujet)s") % {"reference": ticket.reference, "sujet": ticket.sujet}), "commercial_affaire",
                    {"ticket": ticket, "affaire": affaire, "auteur": auteur}, [affaire.responsable.email])


@en_langue_documents
def invitation_portail(contact, lien):
    """Mail d'invitation : le lien d'Authentik sur lequel le client choisit son mot de passe."""
    return _envoyer((_("Votre accès à l'espace support %(PSA_SOCIETE_NOM)s") % {"PSA_SOCIETE_NOM": settings.PSA_SOCIETE_NOM}), "invitation_portail",
                    {"contact": contact, "lien": lien}, [contact.email])


@en_langue_documents
def lien_inscription(email, prenom, lien):
    """Inscription en autonomie : le lien qui prouve que l'adresse est bien la sienne."""
    return _envoyer((_("Créez votre compte sur l'espace support %(PSA_SOCIETE_NOM)s") % {"PSA_SOCIETE_NOM": settings.PSA_SOCIETE_NOM}), "inscription_lien",
                    {"prenom": prenom, "email": email, "lien": lien}, [email])


@en_langue_documents
def inscription_non_reconnue(email, prenom):
    return _envoyer((_("Votre demande de compte sur l'espace support %(PSA_SOCIETE_NOM)s") % {"PSA_SOCIETE_NOM": settings.PSA_SOCIETE_NOM}), "inscription_non_reconnue",
                    {"prenom": prenom, "email": email}, [email])
