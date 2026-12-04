from django.contrib import admin

from .models import ConditionsContrat, Echeancier, Facture, LigneContrat, LigneFacture


class LigneInline(admin.TabularInline):
    model = LigneFacture
    extra = 0


@admin.register(Facture)
class FactureAdmin(admin.ModelAdmin):
    list_display = ("reference", "numero", "genre", "statut", "client", "date")
    list_filter = ("genre", "statut")
    search_fields = ("reference", "numero", "client__nom")
    inlines = [LigneInline]


@admin.register(Echeancier)
class EcheancierAdmin(admin.ModelAdmin):
    list_display = ("proposition", "client", "acompte_pourcentage", "mensuel_debut", "actif")


class LigneContratInline(admin.TabularInline):
    model = LigneContrat
    extra = 0


@admin.register(ConditionsContrat)
class ConditionsContratAdmin(admin.ModelAdmin):
    list_display = ("contrat", "periodicite", "terme", "engagement_mois", "facturer", "controle_parc")
    list_filter = ("periodicite", "facturer")
    inlines = [LigneContratInline]
