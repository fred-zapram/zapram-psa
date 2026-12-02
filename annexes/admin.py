from django.contrib import admin

from .models import PieceJointeDevis, PropositionCommerciale


@admin.register(PieceJointeDevis)
class PieceJointeDevisAdmin(admin.ModelAdmin):
    list_display = ("nom", "devis", "origine", "joindre_signature", "ajoutee_le")
    list_filter = ("origine",)
    raw_id_fields = ("devis",)


@admin.register(PropositionCommerciale)
class PropositionCommercialeAdmin(admin.ModelAdmin):
    list_display = ("titre", "devis", "tlp", "generee_le")
    raw_id_fields = ("devis",)
