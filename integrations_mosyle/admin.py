from django.contrib import admin

from .models import AppareilMosyle, LienMosyle


@admin.register(LienMosyle)
class LienMosyleAdmin(admin.ModelAdmin):
    list_display = ("client", "mode", "etiquette", "derniere_synchro", "en_erreur", "dernier_resultat")
    list_filter = ("mode", "en_erreur")
    readonly_fields = ("derniere_synchro", "dernier_resultat", "en_erreur")


@admin.register(AppareilMosyle)
class AppareilMosyleAdmin(admin.ModelAdmin):
    list_display = ("nom", "client", "modele", "systeme", "version_systeme", "utilisateur", "dernier_contact")
    list_filter = ("systeme", "client")
    search_fields = ("nom", "numero_serie", "utilisateur", "numero_inventaire")
