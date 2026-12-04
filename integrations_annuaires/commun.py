"""Application d'un annuaire aux contacts d'un client : création, mise à jour, départ, retour.

Utilisé par les trois chemins : lecture d'Entra ID ou de Google Workspace (liste complète), et
réception SCIM (une personne à la fois, ou liste complète poussée par le script Active Directory).
"""
from dataclasses import dataclass, field

from django.db import transaction
from django.utils import timezone

from clients.models import Contact
from integrations.base import ErreurConnecteur

from .models import MembreAnnuaire
from django.utils.translation import gettext as _, ngettext

# Champ de la personne → champ du contact. L'annuaire n'efface jamais une valeur du PSA par du vide.
CORRESPONDANCE = (("prenom", "prenom"), ("nom", "nom"), ("email", "email"), ("fonction", "role"),
                  ("telephone", "telephone"), ("mobile", "mobile"))
LONGUEURS = {"prenom": 100, "nom": 100, "role": 100, "telephone": 30, "mobile": 30}


@dataclass
class Personne:
    id_externe: str
    email: str = ""
    prenom: str = ""
    nom: str = ""
    fonction: str = ""
    telephone: str = ""
    mobile: str = ""
    identifiant: str = ""
    actif: bool = True
    donnees: dict = field(default_factory=dict)

    def nettoyee(self):
        self.email = (self.email or "").strip().lower()
        for nom in ("prenom", "nom", "fonction", "telephone", "mobile", "identifiant"):
            setattr(self, nom, (getattr(self, nom) or "").strip())
        if not self.nom:
            # Contact.nom est obligatoire : à défaut, la partie locale de l'adresse.
            self.nom = (self.email.split("@")[0] if self.email else self.identifiant) or _("Sans nom")
        return self


@dataclass
class Bilan:
    crees: int = 0
    mis_a_jour: int = 0
    partis: int = 0
    revenus: int = 0
    ignores: int = 0
    inchanges: int = 0

    def __str__(self):
        morceaux = [
            ngettext("%(n)s créé", "%(n)s créés", self.crees) % {"n": self.crees},
            ngettext("%(n)s mis à jour", "%(n)s mis à jour", self.mis_a_jour) % {"n": self.mis_a_jour},
            ngettext("%(n)s parti", "%(n)s partis", self.partis) % {"n": self.partis},
        ]
        if self.revenus:
            morceaux.append(ngettext("%(n)s revenu", "%(n)s revenus", self.revenus) % {"n": self.revenus})
        if self.ignores:
            morceaux.append(ngettext("%(n)s ignoré", "%(n)s ignorés", self.ignores) % {"n": self.ignores})
        morceaux.append(ngettext("%(n)s inchangé", "%(n)s inchangés", self.inchanges) % {"n": self.inchanges})
        return ", ".join(morceaux) + "."

    def reporter(self, journal):
        if journal is None:
            return
        journal.cree(self.crees)
        journal.maj(self.mis_a_jour + self.partis + self.revenus)
        journal.ignore(self.ignores)


def _contact_par_email(client, email):
    if not email:
        return None
    return client.contacts.filter(email__iexact=email).order_by("parti_le", "pk").first()


def _maj_contact(contact, p):
    """Recopie les valeurs non vides de l'annuaire. Renvoie True si le contact a changé (non enregistré)."""
    change = False
    for de, vers in CORRESPONDANCE:
        valeur = getattr(p, de)
        if vers in LONGUEURS:
            valeur = valeur[:LONGUEURS[vers]]
        if valeur and getattr(contact, vers) != valeur:
            setattr(contact, vers, valeur)
            change = True
    return change


def depart(membre, bilan=None):
    """La personne a quitté l'entreprise (désactivée ou supprimée dans l'annuaire)."""
    maintenant = timezone.now()
    membre.actif = False
    membre.parti_le = maintenant
    membre.save(update_fields=["actif", "parti_le"])
    contact = membre.contact
    if contact.parti_le is None:
        contact.parti_le = maintenant
        contact.save(update_fields=["parti_le"])
    if membre.source.couper_portail:
        from support.models import AccesPortail
        AccesPortail.objects.filter(contact=contact, actif=True).update(actif=False)
    if bilan:
        bilan.partis += 1


def appliquer_personne(source, p, bilan=None):
    """Applique une personne de l'annuaire. Renvoie le MembreAnnuaire, ou None si elle est ignorée."""
    bilan = bilan if bilan is not None else Bilan()
    p = p.nettoyee()
    if not p.id_externe:
        bilan.ignores += 1
        return None
    membre = source.membres.select_related("contact").filter(id_externe=p.id_externe).first()

    if not p.actif:
        if membre and _maj_contact(membre.contact, p):
            membre.contact.save()
        if membre and membre.actif:
            depart(membre, bilan)
        elif membre is None:
            bilan.ignores += 1  # compte désactivé jamais vu : boîte partagée, salle, ancien salarié
        else:
            bilan.inchanges += 1
        return membre

    client = source.client
    contact = membre.contact if membre else _contact_par_email(client, p.email)
    nouveau = contact is None
    if nouveau:
        if not source.creer_contacts:
            bilan.ignores += 1
            return None
        contact = Contact()

    change = _maj_contact(contact, p)
    revenu = contact.parti_le is not None
    if revenu:
        contact.parti_le = None
        change = True
    if nouveau or change:
        contact.save()
    contact.clients.add(client)

    maintenant = timezone.now()
    if membre is None:
        membre = MembreAnnuaire.objects.create(source=source, contact=contact, id_externe=p.id_externe,
                                               identifiant=p.identifiant[:200], donnees=p.donnees, vu_le=maintenant)
    else:
        membre.contact, membre.actif, membre.parti_le, membre.vu_le = contact, True, None, maintenant
        membre.identifiant = p.identifiant[:200] or membre.identifiant
        membre.donnees = p.donnees or membre.donnees
        membre.save()

    if nouveau:
        bilan.crees += 1
    elif revenu:
        bilan.revenus += 1
    elif change:
        bilan.mis_a_jour += 1
    else:
        bilan.inchanges += 1
    return membre


def appliquer(source, personnes, journal=None):
    """Applique la liste COMPLÈTE de l'annuaire : les membres absents de la liste sont partis."""
    personnes = list(personnes)
    actifs = source.membres.filter(actif=True)
    if not any(p.actif for p in personnes) and actifs.exists():
        raise ErreurConnecteur(
            _("L'annuaire n'a renvoyé aucun compte actif : synchronisation arrêtée par précaution "
            "(aucun contact marqué parti). Vérifier le groupe et les droits de l'application."))
    bilan = Bilan()
    vus = set()
    with transaction.atomic():
        for p in personnes:
            membre = appliquer_personne(source, p, bilan)
            if membre:
                vus.add(membre.pk)
        for membre in actifs.exclude(pk__in=vus).select_related("contact", "source"):
            depart(membre, bilan)
    bilan.reporter(journal)
    return bilan
