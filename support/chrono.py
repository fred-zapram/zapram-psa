"""Chrono sur les tickets : à l'arrêt, une saisie de temps décomptée du forfait du client."""
from django import forms
from django.conf import settings

from espace.forms import Disposition

from .models import Probleme, SaisieTemps, TempsProbleme, Ticket
from django.utils.translation import gettext as _, gettext_lazy


class ArretChronoForm(Disposition, forms.Form):
    mode = forms.ChoiceField(choices=SaisieTemps.Mode.choices, initial=SaisieTemps.Mode.DISTANCE)
    description = forms.CharField(max_length=300, required=False, label=gettext_lazy("Ce qui a été fait"))
    facturable = forms.BooleanField(required=False, initial=True)
    rangs = [("mode", "description"), ("facturable",)]


def types_invitation():
    """Tickets de service : ceux où l'on travaille pour le client (réglage CHRONO_TYPES_INVITATION)."""
    return set(getattr(settings, "CHRONO_TYPES_INVITATION", (Ticket.Type.INCIDENT, Ticket.Type.DEMANDE)))


def invitation(ticket):
    return ticket.est_ouvert and ticket.type in types_invitation()


def consigner(ticket, utilisateur, minutes, donnees):
    return SaisieTemps.objects.create(
        ticket=ticket, intervenant=utilisateur, duree_reelle_min=minutes,
        mode=donnees.get("mode") or SaisieTemps.Mode.DISTANCE,
        facturable=donnees.get("facturable", True), description=donnees.get("description", "")[:300])


class ArretProblemeForm(Disposition, forms.Form):
    description = forms.CharField(max_length=300, required=False, label=gettext_lazy("Ce qui a été fait"))
    rangs = [("description",)]


def consigner_probleme(probleme, utilisateur, minutes, donnees):
    """Temps d'analyse d'un problème : suivi à la minute, jamais facturé."""
    return TempsProbleme.objects.create(probleme=probleme, intervenant=utilisateur, duree_min=max(1, minutes),
                                        description=donnees.get("description", "")[:300])


def inscrire():
    from chrono import cibles
    cibles.enregistrer(Ticket, libelle=lambda t: f"{t.reference} · {t.sujet}", url=lambda t: f"/support/{t.numero}/",
                       consigner=consigner, invitation=invitation, formulaire=ArretChronoForm,
                       designation=gettext_lazy("ce ticket"))
    cibles.enregistrer(Probleme, libelle=lambda p: f"{p.reference} · {p.titre}",
                       url=lambda p: f"/support/problemes/{p.numero}/", consigner=consigner_probleme,
                       invitation=lambda p: False, formulaire=ArretProblemeForm, designation=gettext_lazy("ce problème"))
