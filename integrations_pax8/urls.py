from django.urls import path

from . import views

urlpatterns = [
    path("", views.catalogue, name="pax8_catalogue"),
    path("produits/<str:produit_id>/prix/", views.prix, name="pax8_prix"),
    path("abonnements/", views.abonnements, name="pax8_abonnements"),
    path("societes/", views.societes, name="pax8_societes"),
    path("societes/<int:pk>/rattacher/", views.rattacher, name="pax8_rattacher"),
]
