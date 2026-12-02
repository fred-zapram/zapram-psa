"""Branchements : reprise des annexes dans une nouvelle version du devis, envoi en signature."""
from django.db.models.signals import post_save
from django.dispatch import receiver

from commercial.models import Proposition

from .models import PieceJointeDevis, PropositionCommerciale


@receiver(post_save, sender=Proposition, dispatch_uid="annexes_nouvelle_version")
def reprendre_annexes(sender, instance, created, raw=False, **kwargs):
    """Nouvelle version d'un devis : elle reprend les pièces et le texte de la version précédente.

    Les fichiers ne sont pas recopiés dans Nextcloud : les deux versions pointent sur le même
    fichier, qui n'est effacé que lorsque plus aucune version ne s'en sert. Le PDF de la
    proposition commerciale n'est pas repris : il cite le numéro du devis, il faut le régénérer.
    """
    if not created or raw:
        return
    precedente = (Proposition.objects.filter(opportunite_id=instance.opportunite_id, version__lt=instance.version)
                  .order_by("-version").first())
    if precedente is None:
        return
    for pj in precedente.pieces_jointes.exclude(origine=PieceJointeDevis.Origine.PROPOSITION):
        pj.pk = None
        pj.devis = instance
        pj.save()
    pc = PropositionCommerciale.objects.filter(devis=precedente).first()
    if pc is not None:
        pc.pk = None
        pc.devis = instance
        pc.pdf = None
        pc.generee_le = None
        pc.finale = False
        pc.save()


def annexes_signature(sender, proposition=None, **kwargs):
    """Receiver de commercial.signaux.collecter_annexes : [(nom du fichier, octets PDF)]."""
    from .services import annexes_pdf
    if proposition is None:
        return []
    return annexes_pdf(proposition)
