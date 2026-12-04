from django.contrib import admin

from .models import (ArticleFournisseur, BonLivraison, CommandeFournisseur, Entrepot, Fournisseur,
                     LigneCommandeFournisseur, LigneLivraison, LigneReception, MouvementStock, NumeroSerie,
                     Reception, ReglageStock)


class TarifsInline(admin.TabularInline):
    model = ArticleFournisseur
    extra = 0
    autocomplete_fields = ["article"]


@admin.register(Fournisseur)
class FournisseurAdmin(admin.ModelAdmin):
    list_display = ("nom", "siren", "devise", "email", "actif")
    list_filter = ("actif", "devise")
    search_fields = ("nom", "siren", "tva_intracom", "email")
    inlines = [TarifsInline]


class LignesCFInline(admin.TabularInline):
    model = LigneCommandeFournisseur
    extra = 0
    raw_id_fields = ["article", "lignes_client"]


@admin.register(CommandeFournisseur)
class CommandeFournisseurAdmin(admin.ModelAdmin):
    list_display = ("numero", "fournisseur", "statut", "devise", "commandee_le")
    list_filter = ("statut", "devise")
    search_fields = ("numero", "reference_fournisseur", "fournisseur__nom")
    inlines = [LignesCFInline]


class LignesReceptionInline(admin.TabularInline):
    model = LigneReception
    extra = 0


@admin.register(Reception)
class ReceptionAdmin(admin.ModelAdmin):
    list_display = ("commande", "entrepot", "recue_le", "bon_livraison_fournisseur")
    inlines = [LignesReceptionInline]


class LignesLivraisonInline(admin.TabularInline):
    model = LigneLivraison
    extra = 0
    raw_id_fields = ["article", "ligne_client"]


@admin.register(BonLivraison)
class BonLivraisonAdmin(admin.ModelAdmin):
    list_display = ("numero", "client", "statut", "livre_le")
    list_filter = ("statut",)
    search_fields = ("numero", "client__nom")
    inlines = [LignesLivraisonInline]


@admin.register(MouvementStock)
class MouvementStockAdmin(admin.ModelAdmin):
    list_display = ("date", "article", "entrepot", "quantite", "type", "libelle")
    list_filter = ("type", "entrepot")
    search_fields = ("article__libelle", "article__reference", "libelle")


@admin.register(NumeroSerie)
class NumeroSerieAdmin(admin.ModelAdmin):
    list_display = ("numero", "article", "statut", "entrepot", "client")
    list_filter = ("statut",)
    search_fields = ("numero", "article__libelle", "client__nom")


admin.site.register(Entrepot)
admin.site.register(ReglageStock)
