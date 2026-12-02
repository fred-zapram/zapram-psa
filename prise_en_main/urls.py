from django.urls import path

from . import views

urlpatterns = [
    path("", views.postes, name="postes_distance"),
    path("nouveau/", views.poste_formulaire, name="poste_distance_nouveau"),
    path("<int:pk>/", views.poste_formulaire, name="poste_distance"),
    path("<int:pk>/supprimer/", views.poste_supprimer, name="poste_distance_supprimer"),
    path("ticket/<int:numero>/", views.prendre_la_main, name="prendre_la_main"),
]
