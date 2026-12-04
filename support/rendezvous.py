"""Rendez-vous pris depuis le portail sur cal.diy.

Deux usages :

1. Créneau de support de 15 minutes : en répondant à un ticket, l'agent insère un lien
   vers SA page de réservation (réglée dans « Mon agenda de support »). Le client passe
   par le portail (<portail>/tickets/<n>/rdv/?agent=<id>), qui vérifie qu'il a
   accès au ticket puis le renvoie sur cal.diy, nom et adresse pré-remplis.
2. Rendez-vous commercial : bouton « Prendre rendez-vous » du portail, vers la page
   réglée dans CALDIY_TYPE_RDV_COMMERCIAL.

cal.diy rend les métadonnées (metadata[ticket], metadata[portail]) dans son webhook ;
commandes.views.webhook_caldiy passe la main à `traiter_webhook` ci-dessous.
"""
from urllib.parse import urlencode

from django.conf import settings
from django.utils import formats, timezone

from .models import Message, ProfilAgent, Ticket, numero_de_reference
from django.utils.translation import gettext as _

ORIGINE_COMMERCIAL = "commercial"


def _lien(page, params):
    base = (settings.CALDIY_URL or "").rstrip("/")
    page = (page or "").strip().strip("/")
    if not base or not page:
        return ""
    return f"{base}/{page}?{urlencode({k: v for k, v in params.items() if v})}"


def page_agent(agent):
    profil = ProfilAgent.objects.filter(utilisateur=agent).first()
    return profil.page_rdv_support.strip() if profil else ""


def lien_portail_support(ticket, agent):
    """Adresse à coller dans la réponse : passe par le portail, qui contrôle l'accès."""
    if not page_agent(agent):
        return ""
    return f"{settings.SUPPORT_PORTAIL_URL.rstrip('/')}/tickets/{ticket.numero}/rdv/?agent={agent.pk}"


def texte_proposition(ticket, agent):
    lien = lien_portail_support(ticket, agent)
    if not lien:
        return ""
    return ("Si c'est plus simple d'en parler de vive voix, réservez un créneau de 15 minutes avec moi "
            f"au moment qui vous arrange : {lien}")


def _nom(contact):
    return f"{contact.prenom} {contact.nom}".strip() if contact else ""


def lien_cal_support(ticket, agent, contact):
    return _lien(page_agent(agent), {
        "name": _nom(contact), "email": contact.email if contact else "",
        "notes": f"{ticket.reference} · {ticket.sujet}", "metadata[ticket]": ticket.reference})


def lien_cal_commercial(contact, client):
    return _lien(settings.CALDIY_TYPE_RDV_COMMERCIAL, {
        "name": _nom(contact), "email": contact.email,
        "notes": (_("Rendez-vous commercial · %(nom)s") % {"nom": client.nom}) if client else _("Rendez-vous commercial"),
        "metadata[portail]": ORIGINE_COMMERCIAL, "metadata[client]": client.code if client else ""})


def commercial_disponible():
    return bool(settings.CALDIY_URL and settings.CALDIY_TYPE_RDV_COMMERCIAL)


# --- Webhook ---------------------------------------------------------------------

def _quand(debut, fin):
    local = timezone.localtime(debut)
    texte = f"{formats.date_format(local, 'l j F Y')} à {local:%H:%M}"
    if fin:
        texte += (_(" (%(int)s min)") % {"int": int((fin - debut).total_seconds() // 60)})
    return texte


def _ticket(reference):
    numero = numero_de_reference(reference)
    return Ticket.objects.filter(numero=numero).first() if numero else None


def _une_fois(ticket, texte):
    if not ticket.messages.filter(type=Message.Type.SYSTEME, texte=texte).exists():
        from .services import evenement
        evenement(ticket, texte)


def traiter_webhook(infos, metadata):
    """Réservation liée à un ticket ou au portail commercial. Renvoie un résumé, ou None si ce
    n'est pas pour le support (le webhook cherche alors un bon de commande)."""
    evenement = infos["evenement"]
    if metadata.get("ticket"):
        ticket = _ticket(metadata["ticket"])
        if ticket is None:
            return {"ignore": _("ticket inconnu")}
        qui = infos["nom"] or infos["email"] or _("Le client")
        if evenement == "BOOKING_CREATED" and infos["debut"]:
            _une_fois(ticket, (_("%(qui)s a réservé un rendez-vous de support le %(quand)s.") % {"qui": qui, "quand": _quand(infos['debut'], infos['fin'])}))
        elif evenement == "BOOKING_RESCHEDULED" and infos["debut"]:
            _une_fois(ticket, (_("%(qui)s a déplacé son rendez-vous de support au %(quand)s.") % {"qui": qui, "quand": _quand(infos['debut'], infos['fin'])}))
        elif evenement in ("BOOKING_CANCELLED", "BOOKING_REJECTED"):
            _une_fois(ticket, (_("Rendez-vous de support annulé (%(qui)s).") % {"qui": qui}))
        return {"ticket": ticket.reference}
    if metadata.get("portail") == ORIGINE_COMMERCIAL:
        return _commercial(infos, metadata)
    return None


def _commercial(infos, metadata):
    from clients.models import Client
    from commercial.models import Activite
    client = Client.objects.filter(code=str(metadata.get("client") or "").strip()).first() \
        if metadata.get("client") else None
    marque = (_("Réservation cal.diy %(valeur)s") % {"valeur": infos['uid']})
    if infos["evenement"] in ("BOOKING_CANCELLED", "BOOKING_REJECTED", "BOOKING_RESCHEDULED"):
        uid = infos["ancien_uid"] if infos["evenement"] == "BOOKING_RESCHEDULED" else infos["uid"]
        Activite.objects.filter(resultat=f"Réservation cal.diy {uid}", fait=False).update(
            fait=True, fait_le=timezone.now(), resultat=(_("Réservation cal.diy %(uid)s : annulée ou déplacée.") % {"uid": uid}))
        if infos["evenement"] != "BOOKING_RESCHEDULED":
            return {"commercial": "annulé"}
    if not infos["debut"] or Activite.objects.filter(resultat=marque).exists():
        return {"commercial": _("déjà enregistré")}
    qui = infos["nom"] or infos["email"]
    Activite.objects.create(
        type=Activite.Type.RDV, objet=f"Rendez-vous commercial pris sur le portail par {qui} : "
                                      f"{_quand(infos['debut'], infos['fin'])}"[:200],
        echeance=timezone.localtime(infos["debut"]).date(), client=client, resultat=marque,
        responsable=client.responsable if client else None)
    return {"commercial": client.code if client else _("sans client")}
