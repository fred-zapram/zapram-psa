from django.contrib import admin

from .models import Echeancier, Facture, LigneFacture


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
