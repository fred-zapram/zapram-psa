"""Automatismes temporels, lancés toutes les 15 minutes (commande support_automatismes)."""
from datetime import timedelta

from django.conf import settings
from django.db.models import Q
from django.utils import timezone

from . import notifications, services
from .models import Ticket
from django.utils.translation import gettext as _


def relancer_clients(maintenant):
    """En attente du client : relance au bout de N jours, puis résolu sans réponse."""
    n = 0
    attente = Ticket.objects.filter(statut=Ticket.Statut.ATTENTE_CLIENT)
    for t in attente.filter(relance_le__isnull=True,
                            en_pause_depuis__lte=maintenant - timedelta(days=settings.SUPPORT_RELANCE_JOURS)):
        notifications.relance(t)
        Ticket.objects.filter(pk=t.pk).update(relance_le=maintenant)
        services.evenement(t, _("Client relancé automatiquement."))
        n += 1
    limite = maintenant - timedelta(days=settings.SUPPORT_RESOLUTION_SANS_REPONSE_JOURS)
    for t in attente.filter(relance_le__lte=limite):
        t.statut = Ticket.Statut.RESOLU
        t.save()
        services.evenement(t, _("Résolu automatiquement : pas de réponse du client après relance."))
        notifications.resolution(t)
        n += 1
    return n


def fermer_resolus(maintenant):
    limite = maintenant - timedelta(days=settings.SUPPORT_FERMETURE_JOURS)
    n = 0
    for t in Ticket.objects.filter(statut=Ticket.Statut.RESOLU, resolu_le__lte=limite):
        t.statut = Ticket.Statut.FERME
        t.save()
        n += 1
    return n


def alerter_sla(maintenant):
    """Une alerte par ticket dont l'échéance approche ou est dépassée."""
    seuil = maintenant + timedelta(hours=settings.SUPPORT_ALERTE_SLA_HEURES)
    qs = (Ticket.objects.exclude(statut__in=Ticket.STATUTS_TERMINES)
          .filter(en_pause_depuis__isnull=True, alerte_sla_le__isnull=True)
          .filter(Q(resolution_due__lte=seuil) | Q(premiere_reponse_le__isnull=True, premiere_reponse_due__lte=seuil)))
    n = 0
    for t in qs:
        notifications.alerte_sla(t)
        Ticket.objects.filter(pk=t.pk).update(alerte_sla_le=maintenant)
        n += 1
    return n


def lancer(maintenant=None):
    maintenant = maintenant or timezone.now()
    return {"relances": relancer_clients(maintenant), "fermetures": fermer_resolus(maintenant),
            "alertes": alerter_sla(maintenant)}
