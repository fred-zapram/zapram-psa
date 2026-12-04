"""Problèmes (ITIL) : repérer les incidents qui se répètent, regrouper, résoudre d'un coup.

Le PSA ne crée jamais un problème tout seul : il signale les répétitions (même sujet, même
catégorie, « panne générale » le même jour) et propose « Créer un problème » ou « Rattacher ».
Seuils réglables : PROBLEMES_SEUIL (3 incidents) et PROBLEMES_JOURS (7 jours).
"""
import re
import unicodedata
from dataclasses import dataclass, field
from datetime import timedelta

from django.conf import settings
from django.db import transaction
from django.utils import timezone

from .models import Probleme, Ticket
from django.utils.translation import gettext as _

ETIQUETTE_PANNE = "panne-generale"

# Mots trop courants dans les sujets de tickets pour dire que deux incidents se ressemblent.
MOTS_VIDES = set("""
avec dans pour plus pas sans sont mais nous vous leur leurs elle elles ils cette cela depuis
encore toujours plusieurs aussi tres trop tout tous toute toutes faire fait marche marchent
fonctionne fonctionnent probleme problemes souci soucis panne pannes bug bugs erreur erreurs
demande demandes urgent urgence aide besoin bonjour merci impossible bloque bloquee bloques
question ticket incident quand alors avoir etre suis sommes peux peut pouvez rien matin soir
jour jours hier aujourd aujourdhui depuis
""".split())


def _sans_accents(texte):
    return "".join(c for c in unicodedata.normalize("NFKD", texte) if not unicodedata.combining(c))


def mots(texte):
    """Racines des mots significatifs d'un sujet : minuscules, sans accents, 4 lettres et plus, hors mots
    vides, coupées à 6 lettres (« imprimante » et « imprime » donnent la même racine)."""
    brut = re.findall(r"[a-z0-9]+", _sans_accents((texte or "").lower()))
    return {m[:6] for m in brut if len(m) >= 4 and m not in MOTS_VIDES}


def se_ressemblent(a, b):
    """Deux sujets parlent de la même chose : au moins la moitié des mots du plus court en commun."""
    ma, mb = (a if isinstance(a, set) else mots(a)), (b if isinstance(b, set) else mots(b))
    if not ma or not mb:
        return False
    commun = len(ma & mb)
    return commun >= 2 or (commun >= 1 and commun * 2 >= min(len(ma), len(mb)))


def seuil():
    return max(2, int(getattr(settings, "PROBLEMES_SEUIL", 3)))


def jours():
    return max(1, int(getattr(settings, "PROBLEMES_JOURS", 7)))


def incidents_recents(maintenant=None):
    """Incidents des derniers jours qui ne sont ni fusionnés ni déjà rattachés à un problème."""
    maintenant = maintenant or timezone.now()
    return (Ticket.objects.filter(type=Ticket.Type.INCIDENT, cree_le__gte=maintenant - timedelta(days=jours()),
                                  fusionne_dans__isnull=True, probleme__isnull=True)
            .select_related("client", "categorie"))


@dataclass
class Repetition:
    motif: str
    tickets: list = field(default_factory=list)
    categorie: object = None

    @property
    def cle(self):
        return frozenset(t.pk for t in self.tickets)

    @property
    def nb_clients(self):
        return len({t.client_id for t in self.tickets if t.client_id})

    @property
    def ids(self):
        return ",".join(str(t.pk) for t in sorted(self.tickets, key=lambda t: t.numero))


def repetitions_de(ticket, recents=None, maintenant=None):
    """Répétitions où entre ce ticket : [Repetition], la plus large d'abord."""
    if ticket.type != Ticket.Type.INCIDENT or ticket.probleme_id or ticket.fusionne_dans_id:
        return []
    recents = [t for t in (recents if recents is not None else incidents_recents(maintenant)) if t.pk != ticket.pk]
    trouve = []
    mots_t = mots(ticket.sujet)
    semblables = [t for t in recents if se_ressemblent(mots_t, mots(t.sujet))]
    if len(semblables) + 1 >= seuil():
        trouve.append(Repetition(_("Même sujet"), [ticket] + semblables, ticket.categorie))
    if ticket.categorie_id:
        meme_cat = [t for t in recents if t.categorie_id == ticket.categorie_id]
        if len(meme_cat) + 1 >= seuil():
            trouve.append(Repetition((_("Même catégorie « %(categorie)s »") % {"categorie": ticket.categorie}), [ticket] + meme_cat, ticket.categorie))
    if ETIQUETTE_PANNE in ticket.liste_etiquettes:
        jour = timezone.localtime(ticket.cree_le).date()
        pannes = [t for t in recents if ETIQUETTE_PANNE in t.liste_etiquettes
                  and timezone.localtime(t.cree_le).date() == jour]
        if pannes:
            trouve.append(Repetition(_("Panne générale signalée plusieurs fois le même jour"), [ticket] + pannes,
                                     ticket.categorie))
    vus, uniques = set(), []
    for r in sorted(trouve, key=lambda r: -len(r.tickets)):
        if r.cle not in vus:
            vus.add(r.cle)
            r.tickets.sort(key=lambda t: t.numero)
            uniques.append(r)
    return uniques


def repetitions(maintenant=None):
    """Toutes les répétitions repérées en ce moment, pour l'écran Problèmes (sans doublon ni sous-ensemble)."""
    recents = list(incidents_recents(maintenant))
    groupes = []
    for t in recents:
        if t.est_ouvert:
            groupes += repetitions_de(t, recents)
    groupes.sort(key=lambda r: -len(r.tickets))
    retenus = []
    for r in groupes:
        if not any(r.cle <= g.cle for g in retenus):
            retenus.append(r)
    return retenus


def problemes_proches(ticket):
    """Problèmes non résolus auxquels ce ticket pourrait se rattacher : même catégorie ou titre proche."""
    ouverts = Probleme.objects.exclude(statut=Probleme.Statut.RESOLU)
    mots_t = mots(ticket.sujet)
    return [p for p in ouverts.select_related("categorie")
            if (ticket.categorie_id and p.categorie_id == ticket.categorie_id) or se_ressemblent(mots_t, p.titre)]


# --- Opérations -----------------------------------------------------------------------------------

def _evenement(ticket, texte, auteur):
    from .services import evenement
    evenement(ticket, texte, auteur)


@transaction.atomic
def creer(*, titre, auteur=None, tickets=(), **champs):
    p = Probleme.objects.create(titre=titre[:200], cree_par=auteur, **champs)
    rattacher(p, tickets, auteur)
    return p


@transaction.atomic
def rattacher(probleme, tickets, auteur=None):
    """Rattache des incidents au problème. Un ticket déjà sur un autre problème change de problème."""
    n = 0
    for t in tickets:
        if t.probleme_id == probleme.pk:
            continue
        Ticket.objects.filter(pk=t.pk).update(probleme=probleme)
        t.probleme = probleme
        texte = (_("Rattaché au problème %(reference)s « %(titre)s ».") % {"reference": probleme.reference, "titre": probleme.titre})
        if probleme.contournement:
            texte += _(" Un contournement est disponible.")
        _evenement(t, texte, auteur)
        n += 1
    return n


@transaction.atomic
def detacher(probleme, ticket, auteur=None):
    if ticket.probleme_id != probleme.pk:
        return False
    Ticket.objects.filter(pk=ticket.pk).update(probleme=None)
    ticket.probleme = None
    _evenement(ticket, (_("Détaché du problème %(reference)s.") % {"reference": probleme.reference}), auteur)
    return True


def message_de_resolution(probleme):
    """Message proposé aux clients quand le problème est résolu."""
    texte = ("Bonjour,\n\nLe dysfonctionnement à l'origine de votre demande a été identifié et corrigé"
             + (f" : {probleme.resolution.strip()}" if probleme.resolution.strip() else ".")
             + "\n\nSi le souci persiste de votre côté, répondez simplement à ce message.\n\nCordialement,")
    return texte


@transaction.atomic
def resoudre(probleme, *, auteur, resolution="", resoudre_incidents=True, message=""):
    """Problème résolu ; ses incidents ouverts aussi, avec un message commun aux clients."""
    from . import services
    if resolution:
        probleme.resolution = resolution
    probleme.statut = Probleme.Statut.RESOLU
    probleme.save()
    resolus = []
    if resoudre_incidents:
        for t in probleme.incidents_ouverts().select_related("demandeur"):
            services.repondre(t, texte=message, auteur=auteur, statut=Ticket.Statut.RESOLU)
            _evenement(t, (_("Résolu avec le problème %(reference)s.") % {"reference": probleme.reference}), auteur)
            resolus.append(t)
    return resolus
