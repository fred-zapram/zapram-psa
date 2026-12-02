from django.contrib import admin

from .models import Activite, Etape, LigneProposition, Opportunite, Piste, Prestation, Proposition


@admin.register(Etape)
class EtapeAdmin(admin.ModelAdmin):
    list_display = ["nom", "ordre", "probabilite", "nature"]
    list_editable = ["ordre", "probabilite"]


@admin.register(Prestation)
class PrestationAdmin(admin.ModelAdmin):
    list_display = ["libelle", "prix_unitaire", "unite", "recurrent", "actif"]
    list_filter = ["actif", "recurrent", "unite"]
    list_editable = ["prix_unitaire", "actif"]
    search_fields = ["libelle"]


@admin.register(Piste)
class PisteAdmin(admin.ModelAdmin):
    list_display = ["nom", "societe", "client", "source", "statut", "score", "cree_le"]
    list_filter = ["statut", "source"]
    search_fields = ["nom", "societe", "contact_nom", "email"]
    autocomplete_fields = ["client"]


@admin.register(Opportunite)
class OpportuniteAdmin(admin.ModelAdmin):
    list_display = ["intitule", "client", "etape", "montant_ht", "montant_mensuel", "cloture_prevue"]
    list_filter = ["etape"]
    search_fields = ["intitule", "client__nom"]
    autocomplete_fields = ["client", "contact", "piste"]


class LigneInline(admin.TabularInline):
    model = LigneProposition
    extra = 0


@admin.register(Proposition)
class PropositionAdmin(admin.ModelAdmin):
    list_display = ["numero", "version", "opportunite", "statut", "validite"]
    list_filter = ["statut"]
    inlines = [LigneInline]


@admin.register(Activite)
class ActiviteAdmin(admin.ModelAdmin):
    list_display = ["objet", "type", "echeance", "fait", "client", "opportunite"]
    list_filter = ["fait", "type"]
    search_fields = ["objet", "client__nom"]
