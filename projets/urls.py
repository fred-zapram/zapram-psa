from django.urls import path

from . import views as v

urlpatterns = [
    path("", v.liste, name="projets"),
    path("nouveau/", v.nouveau, name="projet_nouveau"),
    path("mes-taches/", v.mes_taches, name="projets_mes_taches"),
    path("modeles/", v.modeles, name="projets_modeles"),
    path("modeles/nouveau/", v.modele, name="projets_modele_nouveau"),
    path("modeles/<int:pk>/", v.modele, name="projets_modele"),
    path("<int:pk>/", v.fiche, name="projet"),
    path("<int:pk>/modifier/", v.modifier, name="projet_modifier"),
    path("<int:pk>/statut/", v.changer_statut, name="projet_statut"),
    path("<int:pk>/modele/", v.appliquer_modele, name="projet_appliquer_modele"),
    path("<int:pk>/lignes-bc/", v.importer_lignes, name="projet_importer_lignes"),
    path("<int:pk>/taches/ajouter/", v.tache_ajouter, name="projet_tache_ajouter"),
    path("taches/<int:pk>/", v.tache, name="projet_tache"),
    path("taches/<int:pk>/statut/", v.tache_statut, name="projet_tache_statut"),
    path("taches/<int:pk>/supprimer/", v.tache_supprimer, name="projet_tache_supprimer"),
    path("taches/<int:pk>/temps/", v.temps_ajouter, name="projet_temps_ajouter"),
    path("temps/<int:pk>/supprimer/", v.temps_supprimer, name="projet_temps_supprimer"),
]
