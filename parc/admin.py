from django.contrib import admin

from .models import Appareil, Perimetre, ServiceCouvert, SourceAppareil, UtilisateurCouvert


class SourceEnLigne(admin.TabularInline):
    model = SourceAppareil
    extra = 0


@admin.register(Appareil)
class AppareilAdmin(admin.ModelAdmin):
    list_display = ("__str__", "client", "type", "numero_serie", "contact", "contrat", "exclu", "retire_le")
    list_filter = ("type", "exclu", "saisi_a_la_main")
    search_fields = ("nom", "numero_serie", "utilisateur", "utilisateur_email", "client__nom")
    inlines = [SourceEnLigne]


admin.site.register(Perimetre)
admin.site.register(UtilisateurCouvert)
admin.site.register(ServiceCouvert)
