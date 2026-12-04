"""Rendez-vous des bons de commande : cal.diy et l'agenda Nextcloud.

Deux façons de caler une intervention :

1. Le client choisit son créneau sur cal.diy (CALDIY_URL). Le PSA lui envoie un lien de
   réservation pré-rempli (nom, e-mail, numéro du BC). cal.diy vérifie les
   disponibilités dans les agendas connectés, crée l'événement et prévient le PSA par
   un webhook signé (BOOKING_CREATED, BOOKING_RESCHEDULED, BOOKING_CANCELLED).
2. L'équipe fixe la date avec le client (téléphone…) et la saisit dans le PSA : l'événement
   est écrit par CalDAV dans le calendrier de travail Nextcloud, partagé au compte de
   service du PSA.
"""
import base64
import hashlib
import hmac
import json
from datetime import datetime, timezone as tz
from urllib.error import HTTPError, URLError
from urllib.parse import quote, urlencode, urlsplit
from urllib.request import Request, urlopen

from django.conf import settings
from django.utils import timezone
from django.utils.translation import gettext as _
from langues.services import en_langue_documents


def domaine_uid():
    """Domaine des identifiants (UID) des rendez-vous : celui de l'adresse de l'équipe."""
    return urlsplit(settings.SUPPORT_CRM_URL).hostname or "localhost"


# --- 1. Lien de réservation cal.diy ------------------------------------------

def lien_reservation(bc):
    """Adresse de réservation pré-remplie pour ce bon de commande, ou "" si non réglée."""
    base = (settings.CALDIY_URL or "").rstrip("/")
    page = (settings.CALDIY_TYPE_RDV or "").strip("/")
    if not base or not page:
        return ""
    contact = bc.contact
    nom = (f"{contact.prenom} {contact.nom}".strip() if contact else "") or bc.client.nom
    params = {"name": nom, "notes": (_("Bon de commande %(numero)s · %(objet)s") % {"numero": bc.numero, "objet": bc.objet}).strip(" ·"),
              "metadata[bon_commande]": bc.numero}
    if bc.email_rdv:
        params["email"] = bc.email_rdv
    return f"{base}/{page}?{urlencode(params)}"


def signature_valide(corps, signature):
    """cal.diy signe le corps brut en HMAC-SHA256 (en-tête X-Cal-Signature-256, hexadécimal)."""
    secret = settings.CALDIY_WEBHOOK_SECRET
    if not secret or not signature:
        return False
    attendu = hmac.new(secret.encode(), corps, hashlib.sha256).hexdigest()
    return hmac.compare_digest(attendu, signature.strip().lower())


def _date(texte):
    if not texte:
        return None
    try:
        d = datetime.fromisoformat(texte.replace("Z", "+00:00"))
    except ValueError:
        return None
    return d if timezone.is_aware(d) else timezone.make_aware(d, tz.utc)


def lire_reservation(donnees):
    """Extrait d'un webhook cal.diy ce qui sert au PSA (dict), ou None si inutilisable."""
    evenement = donnees.get("triggerEvent", "")
    p = donnees.get("payload") or {}
    metadata = p.get("metadata") or {}
    reponses = p.get("responses") or {}
    notes = reponses.get("notes") or {}
    if isinstance(notes, dict):
        notes = notes.get("value", "")
    participants = p.get("attendees") or []
    premier = participants[0] if participants else {}
    lieu = p.get("location") or ""
    infos = {
        "evenement": evenement,
        "uid": p.get("uid") or p.get("bookingId") or "",
        "ancien_uid": p.get("rescheduleUid") or p.get("fromReschedule") or "",
        "debut": _date(p.get("startTime")),
        "fin": _date(p.get("endTime")),
        "lieu": lieu if isinstance(lieu, str) else "",
        "numero": str(metadata.get("bon_commande") or "").strip(),
        "notes": notes or "",
        "email": premier.get("email", ""),
        "nom": premier.get("name", ""),
        "metadata": metadata if isinstance(metadata, dict) else {},
    }
    if not infos["uid"] or not evenement:
        return None
    return infos


# --- 2. Écriture dans l'agenda Nextcloud (CalDAV) -----------------------------

def agenda_configure():
    return bool(settings.NEXTCLOUD_URL and settings.NEXTCLOUD_UTILISATEUR
                and settings.NEXTCLOUD_MOT_DE_PASSE and settings.NEXTCLOUD_AGENDA)


def _echapper(texte):
    return (str(texte).replace("\\", "\\\\").replace(";", "\\;").replace(",", "\\,")
            .replace("\r\n", "\\n").replace("\n", "\\n"))


def _utc(d):
    return d.astimezone(tz.utc).strftime("%Y%m%dT%H%M%SZ")


def _plier(ligne):
    """Lignes iCalendar de 75 octets au plus (RFC 5545, 3.1)."""
    morceaux, brut = [], ligne.encode()
    while len(brut) > 75:
        coupe = 75 if not morceaux else 74
        while coupe and (brut[coupe] & 0xC0) == 0x80:  # ne pas couper un caractère UTF-8
            coupe -= 1
        morceaux.append(brut[:coupe].decode())
        brut = brut[coupe:]
    morceaux.append(brut.decode())
    return "\r\n ".join(morceaux)


@en_langue_documents
def ics(rdv):
    bc = rdv.bon_commande
    resume = (_("Intervention %(nom)s · %(numero)s") % {"nom": bc.client.nom, "numero": bc.numero})
    description = [(_("Bon de commande %(numero)s : %(objet)s") % {"numero": bc.numero, "objet": bc.objet}).rstrip(" :")]
    for l in bc.lignes_sur_place:
        description.append((_("- %(libelle)s × %(quantite)s") % {"libelle": l.libelle, "quantite": l.quantite.normalize()}))
    if bc.contact:
        c = bc.contact
        description.append((_("Contact : %(prenom)s %(nom)s %(valeur)s") % {"prenom": c.prenom, "nom": c.nom, "valeur": c.mobile or c.telephone}).strip())
    visio = rdv.visios.first() if rdv.pk else None
    if visio:
        description.append((_("Visio %(get_outil_display)s : %(lien)s") % {"get_outil_display": visio.get_outil_display(), "lien": visio.lien}))
    description.append(f"{settings.SUPPORT_CRM_URL.rstrip('/')}/commandes/{bc.pk}/")
    lignes = [
        "BEGIN:VCALENDAR", "VERSION:2.0", "PRODID:-//Zapram//Zapram PSA//FR", "CALSCALE:GREGORIAN",
        "BEGIN:VEVENT", f"UID:{rdv.uid}", f"DTSTAMP:{_utc(timezone.now())}",
        f"DTSTART:{_utc(rdv.debut)}", f"DTEND:{_utc(rdv.fin)}",
        f"SUMMARY:{_echapper(resume)}", f"DESCRIPTION:{_echapper(chr(10).join(description))}",
    ]
    if rdv.lieu:
        lignes.append(f"LOCATION:{_echapper(rdv.lieu)}")
    lignes += ["STATUS:CONFIRMED", "END:VEVENT", "END:VCALENDAR"]
    return ("\r\n".join(_plier(l) for l in lignes) + "\r\n").encode()


def _url_evenement(uid):
    racine = settings.NEXTCLOUD_URL.rstrip("/")
    return (f"{racine}/remote.php/dav/calendars/{quote(settings.NEXTCLOUD_UTILISATEUR)}/"
            f"{quote(settings.NEXTCLOUD_AGENDA.strip('/'))}/{quote(uid)}.ics")


def _requete(methode, uid, donnees=None, en_tetes=None):
    jeton = base64.b64encode(
        f"{settings.NEXTCLOUD_UTILISATEUR}:{settings.NEXTCLOUD_MOT_DE_PASSE}".encode()).decode()
    req = Request(_url_evenement(uid), data=donnees, method=methode,
                  headers={"Authorization": f"Basic {jeton}", **(en_tetes or {})})
    return urlopen(req, timeout=20)  # noqa: S310 (URL fixée par les réglages)


class AgendaIndisponible(Exception):
    pass


def ecrire(rdv):
    """Crée ou remplace l'événement dans l'agenda Nextcloud. Lève AgendaIndisponible."""
    if not agenda_configure():
        raise AgendaIndisponible(_("Agenda Nextcloud non réglé (NEXTCLOUD_URL, NEXTCLOUD_AGENDA…)."))
    try:
        _requete("PUT", rdv.uid, ics(rdv), {"Content-Type": "text/calendar; charset=utf-8"}).close()
    except (HTTPError, URLError, OSError) as e:
        raise AgendaIndisponible((_("Nextcloud a refusé l'événement : %(e)s") % {"e": e})) from e


def effacer(rdv):
    if not agenda_configure() or not rdv.agenda_ok:
        return
    try:
        _requete("DELETE", rdv.uid).close()
    except HTTPError as e:
        if e.code != 404:
            raise AgendaIndisponible((_("Nextcloud a refusé la suppression : %(e)s") % {"e": e})) from e
    except (URLError, OSError) as e:
        raise AgendaIndisponible((_("Nextcloud injoignable : %(e)s") % {"e": e})) from e


def corps_json(request):
    try:
        return json.loads(request.body.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError):
        return None
