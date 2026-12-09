"""Types d'objets qui acceptent un chrono, et ce que chaque app fait à l'arrêt.

Chaque app inscrit ses modèles dans son ``AppConfig.ready()`` :

    from chrono import cibles
    cibles.enregistrer(Ticket, libelle=lambda t: f"{t.reference} · {t.sujet}",
                       url=lambda t: f"/support/{t.numero}/", consigner=consigner_ticket,
                       invitation=lambda t: t.est_ouvert, formulaire=ArretTicketForm)

- ``consigner(cible, utilisateur, minutes, donnees)`` crée la saisie de temps et la renvoie
  (``minutes`` : durée réelle à la minute, l'app applique ses propres arrondis ;
  ``donnees`` : champs validés de ``formulaire``, ou {}).
- ``invitation(cible)`` : faut-il proposer de lancer le chrono en ouvrant la fiche ?
- ``formulaire`` : champs demandés à l'arrêt (mode, facturable, description…), avec ``Disposition``.
- ``designation`` : « ce ticket », « cette tâche »… pour l'invitation (« Vous travaillez sur ce ticket ? »).
"""
from dataclasses import dataclass
from typing import Callable

from django.apps import apps
from django.contrib.contenttypes.models import ContentType
from django.utils.translation import gettext as _, gettext_lazy


@dataclass(frozen=True)
class Cible:
    modele: type
    libelle: Callable
    url: Callable
    consigner: Callable
    invitation: Callable = lambda objet: True
    formulaire: type | None = None
    designation: str = gettext_lazy("cette fiche")


_REGISTRE: dict[str, Cible] = {}


def _cle(modele):
    return modele._meta.label_lower


def enregistrer(modele, *, libelle, url, consigner, invitation=None, formulaire=None, designation=None):
    _REGISTRE[_cle(modele)] = Cible(modele, libelle, url, consigner, invitation or (lambda objet: True), formulaire,
                                    designation or gettext_lazy("cette fiche"))


def pour(objet_ou_modele):
    modele = objet_ou_modele if isinstance(objet_ou_modele, type) else type(objet_ou_modele)
    return _REGISTRE.get(_cle(modele))


def pour_type(content_type):
    return _REGISTRE.get(f"{content_type.app_label}.{content_type.model}")


def cle_objet(objet):
    return f"{objet._meta.label_lower}:{objet.pk}"


def depuis_cle(cle):
    """« support.ticket:12 » → l'objet, s'il est d'un type inscrit et existe encore."""
    label, _, pk = (cle or "").partition(":")
    if label not in _REGISTRE or not pk.isdigit():
        return None
    modele = apps.get_model(label)
    return modele.objects.filter(pk=int(pk)).first()


def type_de(objet):
    return ContentType.objects.get_for_model(type(objet))
