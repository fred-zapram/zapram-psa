from django.urls import path

from . import views

urlpatterns = [
    path("", views.catalogue, name="ingram_catalogue"),
    path("commandes/", views.commandes, name="ingram_commandes"),
    path("commandes/<str:numero>/", views.commande, name="ingram_commande"),
    path("commandes/<str:numero>/rattacher/", views.rattacher, name="ingram_rattacher"),
]
