from django.urls import path

from . import views as v

urlpatterns = [
    path("", v.accueil, name="importation"),
    path("modele/<slug:type_>.csv", v.modele, name="importation_modele"),
    path("<int:pk>/", v.mappage, name="importation_mappage"),
    path("<int:pk>/apercu/", v.apercu, name="importation_apercu"),
    path("<int:pk>/importer/", v.executer, name="importation_executer"),
    path("<int:pk>/resultat/", v.resultat, name="importation_resultat"),
    path("<int:pk>/rejets.csv", v.rejets, name="importation_rejets"),
    path("<int:pk>/abandonner/", v.abandonner, name="importation_abandonner"),
]
