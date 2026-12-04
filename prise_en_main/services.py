"""Prise en main d'un poste depuis un ticket, et ID donnés sur le portail."""
from django.core.exceptions import ValidationError
from django.db.models import Q
from django.utils import timezone

from .models import NOMS_OUTILS, Poste, id_lisible, normaliser_id
from django.utils.translation import gettext as _

CLE_SESSION = "prise_en_main_ouvrir"


def postes_du_ticket(ticket):
    """Postes du demandeur d'abord, puis ceux du client, puis ceux donnés avec ce ticket."""
    filtre = Q(ticket_origine=ticket)
    if ticket.demandeur_id:
        filtre |= Q(contact=ticket.demandeur_id)
    if ticket.client_id:
        filtre |= Q(client=ticket.client_id)
    postes = list(Poste.objects.filter(filtre).select_related("contact", "client").distinct())
    postes.sort(key=lambda p: (p.contact_id != ticket.demandeur_id or not ticket.demandeur_id,
                               p.ticket_origine_id != ticket.pk, p.libelle.lower()))
    return postes


def prendre_la_main(ticket, utilisateur, connecteur, *, poste=None, identifiant="", enregistrer=False,
                    nom="", lancer_chrono=False):
    """Note la prise en main dans le ticket et renvoie (poste ou None, lien du logiciel).

    `connecteur` : le logiciel (RustDesk, TeamViewer, AnyDesk) ; pour un poste connu, c'est le sien.
    Avec un ID tapé à la main : le poste est créé pour le client du ticket (et son demandeur) si
    `enregistrer`, sinon rien n'est gardé en dehors de la note du ticket.
    """
    from chrono import services as chrono_services
    from support import services as support_services

    outil = connecteur.code
    if poste is None:
        identifiant = normaliser_id(identifiant, outil)
        poste = Poste.objects.filter(outil=outil, identifiant=identifiant).first()
        if poste is None and enregistrer and ticket.client_id:
            poste = Poste.objects.create(outil=outil, identifiant=identifiant, nom=nom.strip(), client=ticket.client,
                                         contact=ticket.demandeur, ticket_origine=ticket)
    if poste is not None:
        identifiant = poste.identifiant
        poste.derniere_prise_le = timezone.now()
        poste.derniere_prise_par = utilisateur
        champs = ["derniere_prise_le", "derniere_prise_par"]
        if poste.client_id is None and ticket.client_id:
            # Poste donné sans connexion : le ticket a été qualifié depuis, il suit son client.
            poste.client = ticket.client
            champs.append("client")
        poste.save(update_fields=champs)
        quoi = (_("« %(libelle)s » (ID %(id_lisible)s)") % {"libelle": poste.libelle, "id_lisible": poste.id_lisible})
    else:
        quoi = f"l'ID {id_lisible(identifiant)}"
    support_services.evenement(ticket, (_("Prise en main à distance de %(quoi)s avec %(nom)s.") % {"quoi": quoi, "nom": connecteur.nom}), utilisateur)
    if lancer_chrono:
        chrono = chrono_services.chrono_de(utilisateur, ticket)
        if not (chrono and chrono.en_marche):
            chrono_services.demarrer(utilisateur, ticket)
    return poste, connecteur.lien(identifiant)


def memoriser_ouverture(request, ticket, lien, libelle, outil_nom):
    request.session[CLE_SESSION] = {"ticket": ticket.pk, "lien": lien, "libelle": libelle, "outil": outil_nom}


def ouverture_en_attente(request, ticket):
    """Lien à ouvrir une seule fois au retour sur la fiche ticket (après le POST « Prendre la main »)."""
    attente = request.session.get(CLE_SESSION)
    if attente and attente.get("ticket") == ticket.pk:
        del request.session[CLE_SESSION]
        return attente
    return None


def poste_depuis_portail(ticket, valeur, outil, *, connecte):
    """ID donné avec une demande du portail : poste créé s'il est nouveau, noté dans le ticket.

    Sans connexion, l'adresse mail n'est pas prouvée : le poste est marqué « à vérifier » et n'est
    rattaché à la personne qu'une fois connecté, ou par l'équipe.
    """
    from support import services as support_services

    nom_outil = NOMS_OUTILS.get(outil, outil)
    try:
        identifiant = normaliser_id(valeur, outil, chiffres_seuls=True)
    except ValidationError:
        support_services.evenement(ticket, (_("ID %(nom_outil)s donné illisible : « %(valeur)s ».") % {"nom_outil": nom_outil, "valeur": valeur[:40]}))
        return None
    poste = Poste.objects.filter(outil=outil, identifiant=identifiant).first()
    if poste is not None:
        autre = poste.client_id and ticket.client_id and poste.client_id != ticket.client_id
        support_services.evenement(
            ticket, (_("ID %(nom_outil)s donné : %(id_lisible)s, poste déjà connu « %(libelle)s »") % {"nom_outil": nom_outil, "id_lisible": poste.id_lisible, "libelle": poste.libelle})
                    + ((_(" d'un autre client (%(client)s) : à vérifier.") % {"client": poste.client}) if autre else "."))
        return poste
    poste = Poste.objects.create(
        outil=outil, identifiant=identifiant, client=ticket.client, ticket_origine=ticket,
        contact=ticket.demandeur if connecte else None,
        nom=f"Poste de {ticket.demandeur}" if ticket.demandeur_id else "",
        source=Poste.Source.PORTAIL if connecte else Poste.Source.SANS_COMPTE, a_verifier=not connecte)
    support_services.evenement(ticket, (_("ID %(nom_outil)s donné : %(id_lisible)s") % {"nom_outil": nom_outil, "id_lisible": poste.id_lisible})
                                       + ("." if connecte else _(" (sans connexion, à vérifier).")))
    return poste
