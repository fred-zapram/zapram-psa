from django.contrib import admin

from .models import Envoi


@admin.register(Envoi)
class EnvoiAdmin(admin.ModelAdmin):
    list_display = ("cree_le", "genre", "client", "destinataires", "objet", "statut", "par")
    list_filter = ("genre", "statut")
    search_fields = ("objet", "destinataires", "client__nom")
    readonly_fields = [f.name for f in Envoi._meta.fields]
