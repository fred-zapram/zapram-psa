from django.urls import path

from . import views

urlpatterns = [
    path("", views.catalogue, name="tdsynnex_catalogue"),
    path("commandes/", views.commandes, name="tdsynnex_commandes"),
    path("commandes/<int:pk>/", views.commande, name="tdsynnex_commande"),
    path("clients/", views.clients, name="tdsynnex_clients"),
    path("clients/<int:pk>/rattacher/", views.rattacher, name="tdsynnex_rattacher"),
]
