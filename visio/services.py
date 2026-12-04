"""Lancer une visio depuis un ticket ou pour un rendez-vous."""
from django.utils import timezone

from .models import Visio
from django.utils.translation import gettext as _

MESSAGE_CLIENT = ("Bonjour,\n\nJe vous propose de faire le point en visio. Cliquez sur ce lien pour me rejoindre, "
                  "depuis votre navigateur, sans rien installer :\n\n{lien}\n\nÀ tout de suite.")


def lancer(ticket, utilisateur, connecteur, *, envoyer=True):
    """Crée la réunion, la note dans le ticket et, si demandé, envoie le lien au client (réponse du ticket)."""
    from support import services as support_services

    sujet = f"{ticket.reference} · {ticket.sujet}"[:200]
    identifiant, lien = connecteur.creer_reunion(sujet)
    envoyer = bool(envoyer and ticket.email_contact)
    visio = Visio.objects.create(outil=connecteur.code, identifiant=identifiant, lien=lien, sujet=sujet, ticket=ticket,
                                 cree_par=utilisateur, envoyee_au_client=envoyer)
    if envoyer:
        support_services.repondre(ticket, texte=MESSAGE_CLIENT.format(lien=lien), auteur=utilisateur)
    support_services.evenement(
        ticket, (_("Visio %(nom)s créée") % {"nom": connecteur.nom}) + (_(" et envoyée au client") if envoyer else "") + f" : {lien}", utilisateur)
    return visio


def pour_rendez_vous(rdv, utilisateur, connecteur):
    """Crée la réunion du rendez-vous et remet l'événement à jour dans l'agenda Nextcloud.

    Renvoie (visio, avertissement) : l'avertissement dit si l'agenda n'a pas pu être mis à jour.
    """
    from commandes import agenda

    bc = rdv.bon_commande
    sujet = f"{bc.client.nom} · {bc.numero}"[:200]
    duree = max(15, int((rdv.fin - rdv.debut).total_seconds() // 60))
    identifiant, lien = connecteur.creer_reunion(sujet, debut=rdv.debut, duree_min=duree)
    visio = Visio.objects.create(outil=connecteur.code, identifiant=identifiant, lien=lien, sujet=sujet,
                                 rendez_vous=rdv, cree_par=utilisateur)
    avertissement = ""
    # Seuls les rendez-vous écrits par le PSA sont réécrits ; ceux pris sur cal.diy appartiennent à cal.diy.
    if rdv.agenda_ok and rdv.debut > timezone.now():
        try:
            agenda.ecrire(rdv)
        except agenda.AgendaIndisponible as e:
            avertissement = (_("Le lien n'a pas pu être ajouté à l'agenda Nextcloud : %(e)s") % {"e": e})
    return visio, avertissement
