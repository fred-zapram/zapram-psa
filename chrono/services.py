"""Démarrer, mettre en pause, reprendre, arrêter un chrono."""
from django.db import transaction
from django.utils import timezone

from . import cibles
from .models import Chrono
from django.utils.translation import gettext as _


class ChronoRefuse(Exception):
    pass


def chrono_de(utilisateur, objet):
    return Chrono.objects.filter(utilisateur=utilisateur, content_type=cibles.type_de(objet), object_id=objet.pk).first()


def _pauser(chrono, maintenant):
    chrono.cumul_s = chrono.secondes(maintenant)
    chrono.reprise_le = None
    chrono.save(update_fields=["cumul_s", "reprise_le"])


@transaction.atomic
def demarrer(utilisateur, objet, maintenant=None):
    """Lance (ou relance) le chrono de cet objet ; celui qui tournait ailleurs passe en pause."""
    if not cibles.pour(objet):
        raise ChronoRefuse(_("Ce type de fiche n'a pas de chrono."))
    maintenant = maintenant or timezone.now()
    for autre in Chrono.objects.select_for_update().filter(utilisateur=utilisateur, reprise_le__isnull=False):
        if (autre.content_type_id, autre.object_id) != (cibles.type_de(objet).pk, objet.pk):
            _pauser(autre, maintenant)
    chrono, cree = Chrono.objects.get_or_create(
        utilisateur=utilisateur, content_type=cibles.type_de(objet), object_id=objet.pk,
        defaults={"demarre_le": maintenant, "reprise_le": maintenant})
    if not cree and not chrono.en_marche:
        chrono.reprise_le = maintenant
        chrono.save(update_fields=["reprise_le"])
    return chrono


def pause(chrono, maintenant=None):
    if chrono.en_marche:
        _pauser(chrono, maintenant or timezone.now())
    return chrono


def reprendre(chrono, maintenant=None):
    return demarrer(chrono.utilisateur, chrono.cible, maintenant)


@transaction.atomic
def arreter(chrono, donnees=None, minutes=None, maintenant=None):
    """Arrête le chrono et fait créer la saisie de temps par l'app de l'objet. Renvoie la saisie."""
    cible = cibles.pour_type(chrono.content_type)
    objet = chrono.cible
    if not cible or objet is None:
        chrono.delete()
        raise ChronoRefuse(_("La fiche de ce chrono n'existe plus : chrono supprimé."))
    minutes = minutes or chrono.minutes(maintenant)
    saisie = cible.consigner(objet, chrono.utilisateur, minutes, donnees or {})
    chrono.delete()
    return saisie


def abandonner(chrono):
    chrono.delete()


def chronos_de(utilisateur):
    """Chronos de la personne, celui qui tourne en premier, avec le libellé et l'adresse de leur fiche."""
    lignes = []
    for c in Chrono.objects.filter(utilisateur=utilisateur).select_related("content_type"):
        cible, objet = cibles.pour_type(c.content_type), c.cible
        if not cible or objet is None:
            continue
        c.libelle, c.url = cible.libelle(objet), cible.url(objet)
        lignes.append(c)
    lignes.sort(key=lambda c: not c.en_marche)
    return lignes
