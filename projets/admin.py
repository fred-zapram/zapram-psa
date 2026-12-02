from django.contrib import admin

from .models import ModeleProjet, ModeleTache, Projet, SaisieTempsTache, Tache


class ModeleTacheEnLigne(admin.TabularInline):
    model = ModeleTache
    extra = 0


@admin.register(ModeleProjet)
class ModeleProjetAdmin(admin.ModelAdmin):
    list_display = ("nom", "actif")
    inlines = [ModeleTacheEnLigne]


class TacheEnLigne(admin.TabularInline):
    model = Tache
    extra = 0
    fields = ("titre", "etape", "statut", "assigne", "echeance", "estimation_min", "ordre")


@admin.register(Projet)
class ProjetAdmin(admin.ModelAdmin):
    list_display = ("numero", "nom", "client", "statut", "responsable", "date_fin_prevue")
    list_filter = ("statut",)
    search_fields = ("numero", "nom", "client__nom")
    inlines = [TacheEnLigne]


@admin.register(SaisieTempsTache)
class SaisieTempsTacheAdmin(admin.ModelAdmin):
    list_display = ("tache", "intervenant", "date", "duree_min")
