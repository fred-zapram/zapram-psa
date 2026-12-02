from django.urls import path

from . import views

urlpatterns = [
    path("", views.produits, name="infomaniak_produits"),
    path("comptes/", views.comptes, name="infomaniak_comptes"),
    path("comptes/<int:pk>/rattacher/", views.rattacher, name="infomaniak_rattacher"),
]
