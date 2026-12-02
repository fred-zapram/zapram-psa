"""Devis signé → bon de commande brouillon.

Le receiver post_save couvre la signature électronique (le chantier Docuseal passe le
devis à « acceptée » avec Proposition.marquer) comme l'acceptation à la main. Si le
signal commercial.signaux.devis_signe existe, il sert seulement à recopier la date et
le nom du signataire, connus après le passage en « acceptée ».
"""
import logging

from django.db.models.signals import post_save
from django.dispatch import receiver

from commercial.models import Proposition

from .models import BonCommande

journal = logging.getLogger(__name__)


@receiver(post_save, sender=Proposition, dispatch_uid="commandes_devis_accepte")
def devis_accepte(sender, instance, raw=False, **kwargs):
    if raw or instance.statut != Proposition.Statut.ACCEPTEE:
        return
    bc, cree = BonCommande.depuis_devis(instance)
    if cree:
        journal.info("Devis %s accepté : bon de commande %s créé en brouillon.", instance.numero, bc.numero)


def recopier_signature(sender, proposition=None, signature=None, **kwargs):
    if proposition is None:
        return
    bc, _ = BonCommande.depuis_devis(proposition)
    signature = signature or getattr(proposition, "signature", None)
    champs = []
    if getattr(signature, "signee_le", None) and not bc.signe_le:
        bc.signe_le = signature.signee_le
        champs.append("signe_le")
    if getattr(signature, "signataire_nom", "") and not bc.signataire:
        bc.signataire = signature.signataire_nom
        champs.append("signataire")
    if champs:
        bc.save(update_fields=champs + ["modifie_le"])


try:  # signal fourni par le chantier « signature électronique », s'il est en place
    from commercial.signaux import devis_signe
except ImportError:
    devis_signe = None
else:
    devis_signe.connect(recopier_signature, dispatch_uid="commandes_devis_signe")
