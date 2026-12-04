"""Relève de l'adresse du support (IMAP) : chaque mail crée un ticket ou complète le sien.

Rattachement : [ASK-0001] (ou l'ancien [ZAP-0001]) dans l'objet, sinon l'en-tête In-Reply-To / References.
Les réponses automatiques (absences, robots) sont ignorées pour éviter les boucles.
"""
import email
import imaplib
import logging
import re
from email.policy import default as politique
from email.utils import getaddresses, parseaddr

from django.conf import settings
from django.utils.html import strip_tags

from clients.models import Contact

from . import services
from .models import REF_TICKET, Message, Ticket
from django.utils.translation import gettext as _

log = logging.getLogger(__name__)
REF = REF_TICKET  # [ASK-0001], et [ZAP-0001] pour les fils ouverts avant le changement
CITATION = re.compile(r"^(Le .{5,120} a écrit\s*:|On .{5,120} wrote:|-{2,}\s*Original Message|De\s*:\s.+|From:\s.+)$",
                      re.M | re.I)


def est_automatique(msg):
    auto = (msg.get("Auto-Submitted") or "no").lower()
    if auto != "no":
        return True
    if msg.get("X-Autoreply") or msg.get("X-Autorespond"):
        return True
    if (msg.get("Precedence") or "").lower() in ("bulk", "junk", "auto_reply", "list"):
        return True
    expediteur = parseaddr(msg.get("From", ""))[1].lower()
    return expediteur.startswith(("mailer-daemon", "postmaster", "no-reply", "noreply"))


def texte_du_mail(msg):
    partie = msg.get_body(preferencelist=("plain", "html"))
    if partie is None:
        return ""
    contenu = partie.get_content()
    if partie.get_content_type() == "text/html":
        contenu = strip_tags(re.sub(r"<br\s*/?>|</p>|</div>", "\n", contenu, flags=re.I))
    return contenu.strip()


def sans_citation(texte):
    """Garde le nouveau message, sans l'historique cité en dessous."""
    m = CITATION.search(texte)
    if m and m.start() > 0:
        texte = texte[:m.start()]
    lignes = [ligne for ligne in texte.splitlines() if not ligne.startswith(">")]
    return "\n".join(lignes).strip()


def pieces(msg):
    for partie in msg.iter_attachments():
        nom = partie.get_filename()
        if not nom:
            continue
        contenu = partie.get_payload(decode=True) or b""
        yield nom, contenu, partie.get_content_type()


def ticket_cible(msg):
    m = REF.search(msg.get("Subject", ""))
    if m:
        t = Ticket.objects.filter(numero=int(m.group(1))).first()
        if t:
            return t.fusionne_dans or t
    refs = " ".join(filter(None, [msg.get("In-Reply-To"), msg.get("References")])).split()
    if refs:
        message = Message.objects.filter(message_id__in=refs).select_related("ticket").first()
        if message:
            return message.ticket.fusionne_dans or message.ticket
    return None


def traiter(brut):
    """Traite un mail (octets). Renvoie le message créé, ou None s'il est ignoré."""
    msg = email.message_from_bytes(brut, policy=politique)
    message_id = (msg.get("Message-ID") or "").strip()
    if message_id and Message.objects.filter(message_id=message_id).exists():
        return None
    if est_automatique(msg):
        log.info("Mail automatique ignoré : %s", msg.get("Subject"))
        return None
    nom, adresse = parseaddr(msg.get("Reply-To") or msg.get("From", ""))
    adresse = adresse.lower()
    if adresse == settings.SUPPORT_EMAIL.lower():
        return None
    contact = Contact.objects.filter(email__iexact=adresse).first() if adresse else None
    texte = texte_du_mail(msg)
    fichiers = list(pieces(msg))
    ticket = ticket_cible(msg)
    if ticket:
        return services.message_client(ticket, texte=sans_citation(texte) or texte, contact=contact, email=adresse,
                                       fichiers=fichiers, message_id=message_id)
    sujet = REF.sub("", msg.get("Subject", "") or "").strip() or _("(sans objet)")
    client = contact.clients.first() if contact else None
    if not contact and nom:
        texte = f"{nom} <{adresse}>\n\n{texte}"
    copie = [a for _x, a in getaddresses(msg.get_all("Cc", [])) if a]
    if copie:
        texte += "\n\nEn copie : " + ", ".join(copie)
    t = services.creer_ticket(sujet=sujet, description=texte, client=client, demandeur=contact,
                              demandeur_email=adresse, canal=Ticket.Canal.MAIL, fichiers=fichiers,
                              message_id=message_id)
    return t.messages.first()


def relever():
    """Lit les mails non lus de la boîte du support. Renvoie le nombre de mails traités."""
    if not settings.SUPPORT_IMAP_MOT_DE_PASSE:
        log.info("Relève désactivée : SUPPORT_IMAP_MOT_DE_PASSE absent.")
        return 0
    n = 0
    with imaplib.IMAP4_SSL(settings.SUPPORT_IMAP_HOTE) as imap:
        imap.login(settings.SUPPORT_IMAP_UTILISATEUR, settings.SUPPORT_IMAP_MOT_DE_PASSE)
        imap.select(settings.SUPPORT_IMAP_DOSSIER)
        _, donnees = imap.search(None, "UNSEEN")
        for num in donnees[0].split():
            _, parties = imap.fetch(num, "(RFC822)")
            try:
                traiter(parties[0][1])
                n += 1
            except Exception:  # noqa: BLE001 — un mail défectueux ne doit pas bloquer les autres
                log.exception("Mail %s non traité", num)
                imap.store(num, "-FLAGS", "\\Seen")
    return n
