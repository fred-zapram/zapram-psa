"""Réglages du support dans l'admin : catégories, SLA, réponses types, règles, accès au portail.

Le travail quotidien (tickets, base de connaissances, rapports) se fait dans l'espace /support/.
"""
from django.contrib import admin

from .models import (AccesPortail, Article, InvitationPortail, Categorie, CategorieArticle, PolitiqueSLA, RegleAutomatique,
                     ReponseType, Ticket)
from django.utils.translation import gettext_lazy as _


@admin.register(Categorie)
class CategorieAdmin(admin.ModelAdmin):
    list_display = ["__str__", "visible_portail", "ordre"]
    list_editable = ["visible_portail", "ordre"]
    list_filter = ["parent"]


@admin.register(PolitiqueSLA)
class PolitiqueSLAAdmin(admin.ModelAdmin):
    list_display = ["nom", "priorite", "type_client", "premiere_reponse_heures", "resolution_heures",
                    "heures_ouvrees", "actif"]
    list_editable = ["premiere_reponse_heures", "resolution_heures", "heures_ouvrees", "actif"]


@admin.register(ReponseType)
class ReponseTypeAdmin(admin.ModelAdmin):
    list_display = ["titre", "categorie"]
    search_fields = ["titre", "texte"]


@admin.register(RegleAutomatique)
class RegleAutomatiqueAdmin(admin.ModelAdmin):
    list_display = ["nom", "actif", "ordre", "si_canal", "si_type_client", "si_mots", "priorite", "categorie"]
    list_editable = ["actif", "ordre"]
    autocomplete_fields = ["si_client"]
    fieldsets = [
        (None, {"fields": [("nom", "actif", "ordre")]}),
        (_("Si (conditions remplies, toutes vraies)"), {"fields": [("si_canal", "si_type_client"), "si_mots",
                                                                "si_client"]}),
        (_("Alors"), {"fields": [("priorite", "type"), "categorie", "etiquette", "assigner_a"]}),
    ]


@admin.register(AccesPortail)
class AccesPortailAdmin(admin.ModelAdmin):
    list_display = ["contact", "utilisateur", "voit_tout_le_client", "actif"]
    autocomplete_fields = ["contact"]
    raw_id_fields = ["utilisateur"]


@admin.register(CategorieArticle)
class CategorieArticleAdmin(admin.ModelAdmin):
    list_display = ["nom", "ordre"]
    list_editable = ["ordre"]


@admin.register(Article)
class ArticleAdmin(admin.ModelAdmin):
    list_display = ["titre", "rubrique", "statut", "visibilite", "vues", "utile_oui", "utile_non"]
    list_filter = ["statut", "visibilite", "rubrique"]
    search_fields = ["titre", "contenu"]


@admin.register(Ticket)
class TicketAdmin(admin.ModelAdmin):
    """Données brutes, pour dépanner. L'écran de travail est /support/."""
    list_display = ["reference", "sujet", "client", "statut", "priorite", "cree_le"]
    list_filter = ["statut", "priorite", "canal"]
    search_fields = ["sujet", "client__nom", "numero"]
    readonly_fields = ["numero", "sla", "premiere_reponse_due", "resolution_due", "premiere_reponse_le",
                       "resolu_le", "ferme_le", "satisfaction", "satisfaction_commentaire", "cree_le"]
    autocomplete_fields = ["client", "demandeur"]


@admin.register(InvitationPortail)
class InvitationPortailAdmin(admin.ModelAdmin):
    list_display = ["contact", "envoyee_le", "envoyee_par"]
    readonly_fields = ["contact", "compte_authentik", "envoyee_le", "envoyee_par"]
