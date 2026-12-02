from django.contrib import admin

from .models import BonCommande, LigneBonCommande, RendezVous


class LigneInline(admin.TabularInline):
    model = LigneBonCommande
    extra = 0


class RendezVousInline(admin.TabularInline):
    model = RendezVous
    extra = 0


@admin.register(BonCommande)
class BonCommandeAdmin(admin.ModelAdmin):
    list_display = ("numero", "client", "statut", "cree_le")
    list_filter = ("statut",)
    search_fields = ("numero", "client__nom", "objet")
    raw_id_fields = ("client", "opportunite", "proposition", "contact")
    inlines = [LigneInline, RendezVousInline]
