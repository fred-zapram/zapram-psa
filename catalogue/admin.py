from django.contrib import admin

from .models import Article


@admin.register(Article)
class ArticleAdmin(admin.ModelAdmin):
    list_display = ("reference", "libelle", "type", "marque", "prix_vente_ht", "unite", "actif")
    list_filter = ("type", "actif", "recurrent", "unite")
    search_fields = ("reference", "libelle", "marque", "reference_fabricant", "ean", "fournisseur")
