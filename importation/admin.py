from django.contrib import admin

from .models import Correspondance, Importation


@admin.register(Correspondance)
class CorrespondanceAdmin(admin.ModelAdmin):
    list_display = ("type", "entete", "champ", "modifie_le")
    list_filter = ("type",)
    search_fields = ("entete", "champ")


@admin.register(Importation)
class ImportationAdmin(admin.ModelAdmin):
    list_display = ("nom_fichier", "type", "etat", "cree_par", "cree_le", "terminee_le")
    list_filter = ("type", "etat")
    exclude = ("lignes",)
    readonly_fields = ("entetes", "correspondances", "rapport")
