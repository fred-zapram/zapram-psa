"""Branchement des tâches de projet sur le chrono (app `chrono`, voir apps.brancher_chrono)."""
from django import forms
from django.urls import reverse

from espace.forms import Disposition
from django.utils.translation import gettext_lazy as _


class FormulaireArret(Disposition, forms.Form):
    description = forms.CharField(label=_("Ce qui a été fait"), max_length=300, required=False)
    rangs = ["description"]


def libelle(tache):
    return f"{tache.titre} · {tache.projet.nom}"


def url(tache):
    return reverse("projet_tache", args=[tache.pk])


def invitation(tache):
    """Proposer le chrono sur une tâche encore à faire, dans un projet ouvert."""
    from .models import Tache
    return tache.projet.est_ouvert and tache.statut in (Tache.Statut.A_FAIRE, Tache.Statut.EN_COURS)


def consigner(tache, utilisateur, minutes, donnees=None):
    from .models import SaisieTempsTache, Tache
    saisie = SaisieTempsTache.objects.create(
        tache=tache, intervenant=utilisateur, duree_min=max(1, int(minutes)),
        description=((donnees or {}).get("description") or "")[:300])
    if tache.statut == Tache.Statut.A_FAIRE:
        tache.statut = Tache.Statut.EN_COURS
        tache.save(update_fields=["statut"])
    return saisie
