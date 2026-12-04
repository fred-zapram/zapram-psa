"""Synchronisations Datto RMM : parc (sites et appareils) et alertes (vers les tickets du support)."""
import re

from django.db import transaction
from django.utils import timezone
from django.utils.formats import date_format

from clients.models import Client
from integrations.models import LienExterne
from support import services
from support.models import Priorite as PrioriteTicket
from support.models import Ticket

from .api import horodatage
from .models import CODE, RANG_PRIORITE, AlerteDatto, AppareilDatto, sites
from django.utils.translation import gettext as _, gettext_lazy

MOTIF_CODE_CLIENT = re.compile(r"\bCU\d{4}-\d{4,}\b", re.IGNORECASE)

PRIORITE_TICKET = {"Critical": PrioriteTicket.URGENTE, "High": PrioriteTicket.HAUTE,
                   "Moderate": PrioriteTicket.NORMALE}
ETIQUETTE = gettext_lazy("Datto RMM")


def client_par_code(*textes):
    """Client dont le code (CUAAMM-XXXX) figure dans le nom ou la description du site Datto."""
    for texte in textes:
        for code in MOTIF_CODE_CLIENT.findall(texte or ""):
            client = Client.objects.filter(code_client__iexact=code).first()
            if client:
                return client
    return None


def _site(uid, nom, maintenant):
    lien, cree = LienExterne.objects.get_or_create(
        integration=CODE, genre="site", id_externe=uid, defaults={"libelle": nom[:255], "vu_le": maintenant})
    return lien, cree


# --- Parc : sites et appareils -------------------------------------------------------------------
def synchroniser_parc(api, connecteur, journal, maintenant=None):
    maintenant = maintenant or timezone.now()
    associer = connecteur.reglage("associer_par_code")
    sites_vus = set()
    for s in api.sites():
        uid = s.get("uid")
        if not uid:
            journal.ignore()
            continue
        sites_vus.add(uid)
        lien, cree = _site(uid, s.get("name") or uid, maintenant)
        etat = s.get("devicesStatus") or {}
        lien.libelle = (s.get("name") or uid)[:255]
        lien.donnees = {**(lien.donnees or {}),
                        "description": s.get("description") or "",
                        "appareils": etat.get("numberOfDevices") or 0,
                        "en_ligne": etat.get("numberOfOnlineDevices") or 0,
                        "hors_ligne": etat.get("numberOfOfflineDevices") or 0,
                        "url_portail": s.get("portalUrl") or ""}
        if associer and not lien.donnees.get("manuel"):
            trouve = client_par_code(s.get("name"), s.get("description"))
            if trouve and lien.client_id != trouve.pk:
                lien.client = trouve
                journal.note(f"Site « {lien.libelle} » rattaché à {trouve.code_client} par son code client.")
        lien.vu_le = maintenant
        lien.save()
        journal.cree() if cree else journal.maj()
        try:
            _appareils(api, lien, journal)
        except Exception as e:  # noqa: BLE001 : un site en échec n'arrête pas les autres
            journal.erreur(f"Appareils du site « {lien.libelle} » : {e}")
    # Sites disparus de Datto : on garde le lien (rattachement fait à la main), sans appareils.
    disparus = sites().exclude(id_externe__in=sites_vus)
    n = AppareilDatto.objects.filter(site__in=disparus).delete()[0]
    if n:
        journal.note(f"{n} appareil(s) de sites supprimés dans Datto retirés.")
    return journal


def _appareils(api, lien, journal):
    vus = set()
    for d in api.appareils_du_site(lien.id_externe):
        uid = d.get("uid")
        if not uid or d.get("deleted"):
            continue
        vus.add(uid)
        type_ = d.get("deviceType") or {}
        av = d.get("antivirus") or {}
        pm = d.get("patchManagement") or {}
        _, cree = AppareilDatto.objects.update_or_create(uid=uid, defaults={
            "site": lien,
            "nom_hote": (d.get("hostname") or uid)[:200],
            "description": (d.get("description") or "")[:300],
            "categorie": (type_.get("category") or "")[:50],
            "type": (type_.get("type") or "")[:50],
            "systeme": (d.get("operatingSystem") or "")[:200],
            "dernier_utilisateur": (d.get("lastLoggedInUser") or "")[:200],
            "en_ligne": bool(d.get("online")),
            "vu_le": horodatage(d.get("lastSeen")),
            "ip_interne": (d.get("intIpAddress") or "")[:100],
            "ip_externe": (d.get("extIpAddress") or "")[:100],
            "antivirus": (av.get("antivirusProduct") or "")[:100],
            "etat_antivirus": (av.get("antivirusStatus") or "")[:40],
            "etat_correctifs": (pm.get("patchStatus") or "")[:40],
            "redemarrage_requis": bool(d.get("rebootRequired")),
            "url_portail": (d.get("portalUrl") or "")[:500],
            "url_distance": (d.get("webRemoteUrl") or "")[:500],
        })
        journal.cree() if cree else journal.maj()
    AppareilDatto.objects.filter(site=lien).exclude(uid__in=vus).delete()


# --- Alertes → tickets ---------------------------------------------------------------------------
def synchroniser_alertes(api, connecteur, journal, maintenant=None):
    maintenant = maintenant or timezone.now()
    vues = set()
    for a in api.alertes_ouvertes():
        uid = a.get("alertUid")
        if not uid or a.get("resolved"):
            continue
        vues.add(uid)
        alerte, cree = _enregistrer_alerte(a, maintenant)
        journal.cree() if cree else journal.ignore()
        if a.get("muted"):
            continue
        try:
            ticket = creer_ticket_si_besoin(alerte, connecteur)
        except Exception as e:  # noqa: BLE001
            journal.erreur(f"Ticket pour l'alerte {uid} : {e}")
            continue
        if ticket:
            journal.note(f"{ticket.reference} : {ticket.sujet}")
    _cloturer_disparues(connecteur, journal, vues, maintenant)
    if connecteur.reglage("resoudre_alertes"):
        _resoudre_dans_datto(api, journal, maintenant)
    return journal


def _enregistrer_alerte(a, maintenant):
    source = a.get("alertSourceInfo") or {}
    contexte = a.get("alertContext") or {}
    site = None
    if source.get("siteUid"):
        site, _ = _site(source["siteUid"], source.get("siteName") or source["siteUid"], maintenant)
    appareil = AppareilDatto.objects.filter(uid=source.get("deviceUid") or "").first()
    priorite = a.get("priority") if a.get("priority") in RANG_PRIORITE else "Unknown"
    return AlerteDatto.objects.update_or_create(uid=a["alertUid"], defaults={
        "site": site, "appareil": appareil,
        "nom_appareil": (source.get("deviceName") or (appareil.nom_hote if appareil else ""))[:200],
        "priorite": priorite,
        "diagnostic": a.get("diagnostics") or "",
        "nature": str(contexte.get("@class") or "")[:60],
        "contexte": contexte,
        "ouverte_le": horodatage(a.get("timestamp")) or maintenant,
        "resolue_le": None,
    })


def _description(alerte):
    lignes = [(_("Alerte Datto RMM (%(priorite)s) : %(libelle_nature)s.") % {"priorite": alerte.get_priorite_display().lower(), "libelle_nature": alerte.libelle_nature}),
              (_("Appareil : %(valeur)s") % {"valeur": alerte.nom_appareil or _("inconnu")})]
    if alerte.site:
        lignes.append((_("Site Datto : %(libelle)s") % {"libelle": alerte.site.libelle}))
    if alerte.ouverte_le:
        lignes.append((_("Ouverte le %(date)s") % {"date": date_format(timezone.localtime(alerte.ouverte_le), "SHORT_DATETIME_FORMAT")}))
    if alerte.diagnostic:
        lignes += ["", alerte.diagnostic.strip()]
    if alerte.appareil and alerte.appareil.url_portail:
        lignes += ["", (_("Appareil dans Datto RMM : %(url_portail)s") % {"url_portail": alerte.appareil.url_portail})]
    return "\n".join(lignes)


@transaction.atomic
def creer_ticket_si_besoin(alerte, connecteur):
    """Ouvre un ticket pour l'alerte, ou la rattache au ticket encore ouvert de la même panne.

    Renvoie le ticket créé, sinon None.
    """
    if alerte.ticket_id or not connecteur.reglage("creer_tickets"):
        return None
    seuil = RANG_PRIORITE.get(connecteur.reglage("priorite_minimale") or "Moderate", 3)
    if RANG_PRIORITE.get(alerte.priorite, 0) < seuil:
        return None
    client = alerte.site.client if alerte.site else None
    if client is None and not connecteur.reglage("tickets_sans_client"):
        return None
    # Même appareil, même moniteur, ticket encore ouvert : pas de doublon (appareil qui clignote, etc.).
    if alerte.nom_appareil:
        jumelle = (AlerteDatto.objects.filter(nom_appareil=alerte.nom_appareil, nature=alerte.nature,
                                              ticket__isnull=False)
                   .exclude(pk=alerte.pk).exclude(ticket__statut__in=Ticket.STATUTS_TERMINES)
                   .select_related("ticket").order_by("-ouverte_le").first())
        if jumelle:
            alerte.ticket = jumelle.ticket
            alerte.save(update_fields=["ticket"])
            services.evenement(jumelle.ticket, (_("Nouvelle alerte Datto RMM sur le même appareil : %(resume)s") % {"resume": alerte.resume}))
            return None
    ticket = services.creer_ticket(
        sujet=f"{alerte.nom_appareil or 'Appareil'} : {alerte.resume}",
        description=_description(alerte), client=client, canal=Ticket.Canal.INTERNE,
        type=Ticket.Type.INCIDENT, priorite=PRIORITE_TICKET.get(alerte.priorite, PrioriteTicket.BASSE),
        etiquettes=ETIQUETTE)
    alerte.ticket = ticket
    alerte.save(update_fields=["ticket"])
    return ticket


def _cloturer_disparues(connecteur, journal, vues, maintenant):
    """Alertes absentes de la liste des alertes ouvertes : résolues dans Datto."""
    resoudre = connecteur.reglage("resoudre_tickets")
    for alerte in AlerteDatto.objects.filter(resolue_le__isnull=True).exclude(uid__in=vues).select_related("ticket"):
        alerte.resolue_le = maintenant
        alerte.save(update_fields=["resolue_le"])
        journal.maj()
        ticket = alerte.ticket
        if not ticket or not ticket.est_ouvert:
            continue
        if ticket.alertes_datto.filter(resolue_le__isnull=True).exists():
            continue  # une autre alerte de la même panne court encore
        services.evenement(ticket, (_("Alerte résolue dans Datto RMM : %(resume)s") % {"resume": alerte.resume}))
        if resoudre and ticket.statut == Ticket.Statut.NOUVEAU:
            ticket.statut = Ticket.Statut.RESOLU
            ticket.save()
            journal.note(f"{ticket.reference} résolu : l'alerte a disparu de Datto RMM.")


def _resoudre_dans_datto(api, journal, maintenant):
    """Ticket résolu ou fermé dans le PSA : l'alerte encore ouverte est résolue dans Datto."""
    a_resoudre = AlerteDatto.objects.filter(resolue_le__isnull=True, ticket__statut__in=Ticket.STATUTS_TERMINES)
    for alerte in a_resoudre.select_related("ticket"):
        try:
            api.resoudre_alerte(alerte.uid)
        except Exception as e:  # noqa: BLE001
            journal.erreur(f"Résolution de l'alerte {alerte.uid} dans Datto : {e}")
            continue
        alerte.resolue_le = maintenant
        alerte.save(update_fields=["resolue_le"])
        journal.note(f"Alerte résolue dans Datto RMM ({alerte.ticket.reference}).")
