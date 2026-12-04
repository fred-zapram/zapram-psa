from django.urls import path

from . import views as v

urlpatterns = [
    path("", v.commandes, name="achats_commandes"),
    path("besoins/", v.besoins, name="achats_besoins"),
    path("nouvelle/", v.commande_modifier, name="achats_commande_nouvelle"),
    path("<int:pk>/", v.commande, name="achats_commande"),
    path("<int:pk>/modifier/", v.commande_modifier, name="achats_commande_modifier"),
    path("<int:pk>/action/", v.commande_action, name="achats_commande_action"),
    path("<int:pk>/recevoir/", v.recevoir, name="achats_recevoir"),
    path("fournisseurs/", v.fournisseurs, name="achats_fournisseurs"),
    path("fournisseurs/nouveau/", v.fournisseur_modifier, name="achats_fournisseur_nouveau"),
    path("fournisseurs/<int:pk>/", v.fournisseur, name="achats_fournisseur"),
    path("fournisseurs/<int:pk>/modifier/", v.fournisseur_modifier, name="achats_fournisseur_modifier"),
    path("stock/", v.stock, name="achats_stock"),
    path("stock/article/<int:pk>/", v.stock_article, name="achats_stock_article"),
    path("stock/mouvements/", v.mouvements, name="achats_mouvements"),
    path("stock/series/", v.series, name="achats_series"),
    path("entrepots/", v.entrepots, name="achats_entrepots"),
    path("entrepots/nouveau/", v.entrepot_modifier, name="achats_entrepot_nouveau"),
    path("entrepots/<int:pk>/", v.entrepot_modifier, name="achats_entrepot"),
    path("livraisons/", v.livraisons, name="achats_livraisons"),
    path("livraisons/nouveau/", v.livraison_modifier, name="achats_livraison_nouveau"),
    path("livraisons/depuis-bc/<int:bc_pk>/", v.livraison_depuis_bc, name="achats_livraison_depuis_bc"),
    path("livraisons/<int:pk>/", v.livraison, name="achats_livraison"),
    path("livraisons/<int:pk>/modifier/", v.livraison_modifier, name="achats_livraison_modifier"),
    path("livraisons/<int:pk>/action/", v.livraison_action, name="achats_livraison_action"),
]
