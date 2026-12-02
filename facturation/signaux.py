"""Devis accepté (à la main, par Pennylane ou par la signature électronique) → échéancier de facturation,
et facture d'acompte préparée « à émettre » si le réglage prévoit un acompte. Rien ne part chez Pennylane
sans un clic : l'équipe relit l'acompte puis l'émet."""
from django.db import transaction
from django.db.models.signals import post_save
from django.dispatch import receiver

from commercial.models import Proposition


@receiver(post_save, sender=Proposition)
def devis_accepte(sender, instance, created, raw=False, **kwargs):
    if raw or instance.statut != Proposition.Statut.ACCEPTEE:
        return
    transaction.on_commit(lambda: preparer_apres_acceptation(instance.pk))


def preparer_apres_acceptation(pk):
    from . import services
    from .models import Echeancier
    proposition = Proposition.objects.filter(pk=pk, statut=Proposition.Statut.ACCEPTEE).first()
    if proposition is None or Echeancier.objects.filter(proposition=proposition).exists():
        return
    echeancier, cree = services.ouvrir_echeancier(proposition)
    if cree and echeancier.acompte_pourcentage > 0 and echeancier.total_ponctuel > 0:
        services.preparer_acompte(echeancier)
