from django.urls import path

from . import vues_reglages as v

urlpatterns = [
    path("cles/ajouter/", v.ajouter, name="unifi_cle_ajouter"),
    path("cles/<int:pk>/verifier/", v.verifier, name="unifi_cle_verifier"),
    path("cles/<int:pk>/supprimer/", v.supprimer, name="unifi_cle_supprimer"),
]
