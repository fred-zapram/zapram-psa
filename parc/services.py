"""Consolidation du parc et calcul du périmètre des contrats MSP.

`consolider()` relit les appareils remontés par les outils (parc/sources.py) et met à jour le parc :
- un appareil est reconnu par son outil et son identifiant, sinon par son numéro de série,
  sinon (outil sans numéro de série, Datto RMM) par son nom ;
- l'utilisateur est relié au contact du client qui a la même adresse e-mail ;
- un appareil que plus aucun outil ne remonte est marqué retiré (il ne compte plus) ;
- les contrats MSP en mode automatique reçoivent les nouveaux appareils et leurs utilisateurs.
Un appareil saisi à la main n'est jamais retiré automatiquement.
"""
import logging
from collections import Counter, defaultdict

from django.db import transaction
from django.utils import timezone

from clients.models import Client, Contrat

from .models import Appareil, Perimetre, SourceAppareil, UtilisateurCouvert
from .sources import LECTEURS, tous_les_releves
from django.utils.translation import gettext_lazy as _

log = logging.getLogger(__name__)

SERIES_VIDES = {"", "0", "NONE", "NULL", "UNKNOWN", "N/A", "DEFAULT STRING", "TO BE FILLED BY O.E.M.",
                "SYSTEM SERIAL NUMBER", "0123456789"}
CHAMPS_RELEVE = ("type", "nom", "modele", "systeme", "utilisateur", "utilisateur_email")


def serie_normalisee(valeur):
    s = (valeur or "").strip().upper()
    return "" if s in SERIES_VIDES else s[:100]


def _nom(valeur):
    return (valeur or "").strip().lower()


@transaction.atomic
def consolider(clients=None):
    """Met à jour le parc des clients donnés (tous par défaut). Renvoie un Counter des changements."""
    ids = {c.pk if isinstance(c, Client) else int(c) for c in clients} if clients is not None else None
    releves = [r for r in tous_les_releves() if ids is None or r.client_id in ids]
    par_client = defaultdict(list)
    for r in releves:
        par_client[r.client_id].append(r)
    # Clients dont le parc contient des appareils venus d'un outil : à revoir même s'ils n'ont plus rien.
    a_revoir = set(par_client) | set(
        Appareil.objects.filter(saisi_a_la_main=False, retire_le__isnull=True)
        .filter(**({"client_id__in": ids} if ids is not None else {})).values_list("client_id", flat=True))
    sources = {(s.source, s.id_source): s for s in SourceAppareil.objects.select_related("appareil")}
    bilan = Counter()
    maintenant = timezone.now()
    for client in Client.objects.filter(pk__in=a_revoir):
        _consolider_client(client, par_client.get(client.pk, []), sources, maintenant, bilan)
        relier_contacts(client)
        rattacher_aux_contrats(client)
    return bilan


def _consolider_client(client, releves, sources, maintenant, bilan):
    parc = list(Appareil.objects.filter(client=client).prefetch_related("sources"))
    par_serie = {serie_normalisee(a.numero_serie): a for a in parc if serie_normalisee(a.numero_serie)}
    ordre = list(LECTEURS)
    releves = sorted(releves, key=lambda r: ordre.index(r.source) if r.source in ordre else len(ordre))
    remplis, gardes = set(), set()

    for r in releves:
        serie = serie_normalisee(r.numero_serie)
        src = sources.get((r.source, r.id_source))
        appareil = None
        if src is not None:
            if src.appareil.client_id == client.pk:
                appareil = next((a for a in parc if a.pk == src.appareil_id), src.appareil)
            else:  # l'appareil a changé de client dans l'outil
                src.delete()
                sources.pop((r.source, r.id_source), None)
                src = None
        if appareil is None and serie:
            appareil = par_serie.get(serie)
        if appareil is None and not serie and _nom(r.nom):
            appareil = next((a for a in parc if _nom(a.nom) == _nom(r.nom)
                             and r.source not in {s.source for s in a.sources.all()}), None)
        if appareil is None:
            appareil = Appareil(client=client, numero_serie=serie)
            bilan["ajoutes"] += 1
            parc.append(appareil)
        elif appareil.retire_le:
            bilan["revenus"] += 1

        # La première source (par priorité) fixe la description ; les suivantes complètent les vides.
        premier = appareil.pk not in remplis
        for champ in CHAMPS_RELEVE:
            valeur = (getattr(r, champ) or "")[:Appareil._meta.get_field(champ).max_length]
            if valeur and (premier or not getattr(appareil, champ)):
                setattr(appareil, champ, valeur)
        if serie and not appareil.numero_serie:
            appareil.numero_serie = serie
        if r.dernier_contact and (not appareil.dernier_contact or r.dernier_contact > appareil.dernier_contact):
            appareil.dernier_contact = r.dernier_contact
        appareil.retire_le = None
        appareil.save()
        remplis.add(appareil.pk)
        if serie:
            par_serie[serie] = appareil
        if src is None:
            src = SourceAppareil.objects.create(appareil=appareil, source=r.source, id_source=r.id_source,
                                                vu_le=maintenant)
            sources[(r.source, r.id_source)] = src
        elif src.appareil_id != appareil.pk:  # deux fiches fusionnées par le numéro de série
            SourceAppareil.objects.filter(pk=src.pk).update(appareil=appareil, vu_le=maintenant)
        else:
            SourceAppareil.objects.filter(pk=src.pk).update(vu_le=maintenant)
        gardes.add(src.pk)

    # Sources plus remontées : on les oublie. Appareils sans source (et pas saisis à la main) : retirés.
    oubliees = SourceAppareil.objects.filter(appareil__client=client).exclude(pk__in=gardes)
    for s in oubliees:
        sources.pop((s.source, s.id_source), None)
    oubliees.delete()
    bilan["retires"] += (Appareil.objects
                         .filter(client=client, saisi_a_la_main=False, retire_le__isnull=True, sources__isnull=True)
                         .update(retire_le=maintenant))


def relier_contacts(client):
    """Relie chaque appareil au contact du client qui porte l'e-mail de son utilisateur."""
    par_email = {}
    for c in client.contacts.exclude(email=""):
        par_email.setdefault(c.email.strip().lower(), c)
    for a in Appareil.objects.filter(client=client, contact_choisi=False):
        contact = par_email.get(a.utilisateur_email.strip().lower()) if a.utilisateur_email else None
        if a.contact_id != (contact.pk if contact else None):
            a.contact = contact
            a.save(update_fields=["contact", "modifie_le"])


def contrat_msp_automatique(client, jour=None):
    """Le contrat MSP en cours du client qui reçoit les nouveaux appareils (le plus récent), ou None."""
    for c in Contrat.objects.filter(client=client, perimetre__auto_appareils=True).order_by("-debut", "-pk"):
        if c.en_cours(jour):
            return c
    return None


def rattacher_aux_contrats(client):
    """Rattache au contrat MSP automatique les appareils actifs sans contrat en cours, puis compte les utilisateurs."""
    cible = contrat_msp_automatique(client)
    if cible:
        for a in (Appareil.objects.filter(client=client, retire_le__isnull=True, exclu=False)
                  .select_related("contrat")):
            if a.contrat_id and a.contrat.en_cours():
                continue
            if a.contrat_id != cible.pk:
                a.contrat = cible
                a.save(update_fields=["contrat", "modifie_le"])
    for p in Perimetre.objects.filter(contrat__client=client, auto_utilisateurs=True).select_related("contrat"):
        compter_utilisateurs(p.contrat)


def compter_utilisateurs(contrat):
    """Ajoute les utilisateurs des appareils couverts ; enlève ceux ajoutés ainsi qui n'en ont plus."""
    contacts = set(contrat.appareils_couverts.filter(retire_le__isnull=True, contact__isnull=False)
                   .values_list("contact_id", flat=True))
    deja = {u.contact_id: u for u in contrat.utilisateurs_couverts.all()}
    for contact_id in contacts - set(deja):
        UtilisateurCouvert.objects.create(contrat=contrat, contact_id=contact_id,
                                          origine=UtilisateurCouvert.Origine.AUTO)
    contrat.utilisateurs_couverts.filter(origine=UtilisateurCouvert.Origine.AUTO, exclu=False).exclude(
        contact_id__in=contacts).delete()


def compteurs(contrat):
    """Ce que couvre un contrat : base des futures offres MSP."""
    appareils = list(contrat.appareils_couverts.filter(retire_le__isnull=True))
    par_type = Counter(a.type for a in appareils)
    libelles = dict(Appareil.Type.choices)
    services = list(contrat.services_couverts.all())
    return {
        "appareils": len(appareils),
        "par_type": [(libelles[t], par_type[t]) for t in libelles if par_type[t]],
        "utilisateurs": contrat.utilisateurs_couverts.filter(exclu=False).count(),
        "services": sum(s.quantite for s in services),
        "lignes_services": len(services),
    }


def non_couverts(client):
    """Appareils actifs du client sans contrat en cours et pas marqués hors contrat."""
    return [a for a in Appareil.objects.filter(client=client, retire_le__isnull=True, exclu=False)
            .select_related("contrat", "contact") if not (a.contrat_id and a.contrat.en_cours())]


def consolider_sans_echec(clients=None):
    """Appelé après une synchronisation : une erreur ici ne doit jamais faire échouer la synchro."""
    try:
        return consolider(clients)
    except Exception:  # noqa: BLE001
        log.exception("Consolidation du parc")
        return None

