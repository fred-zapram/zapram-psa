"""Passages de statut d'un devis et leurs suites dans le pipeline.

Partagés par les boutons de la page du devis et par la signature électronique (Sign / Docuseal),
pour que l'affaire avance de la même façon quel que soit le chemin.
"""
from django.db import transaction

from .models import Etape, Proposition


@transaction.atomic
def marquer_envoyee(prop):
    """Devis envoyé : relance programmée, affaire avancée à la première étape à 50 % ou plus."""
    prop.marquer(Proposition.Statut.ENVOYEE)
    o = prop.opportunite
    etape = Etape.objects.filter(nature=Etape.Nature.EN_COURS, probabilite__gte=50).first()
    if etape and o.etape.nature == Etape.Nature.EN_COURS and o.etape.ordre < etape.ordre:
        o.changer_etape(etape)


@transaction.atomic
def marquer_acceptee(prop):
    """Devis accepté : l'affaire passe à l'étape gagnée et le prospect devient client."""
    prop.marquer(Proposition.Statut.ACCEPTEE)
    o = prop.opportunite
    gagnee = Etape.objects.filter(nature=Etape.Nature.GAGNEE).first()
    if gagnee and o.etape_id != gagnee.pk:
        o.changer_etape(gagnee)
