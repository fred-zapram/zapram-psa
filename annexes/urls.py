"""Adresses sous /propositions/ : servies par le module Commercial (droits)."""
from django.urls import path

from . import views as v

urlpatterns = [
    path("<int:pk>/annexes/ajouter/", v.ajouter, name="annexes_ajouter"),
    path("<int:pk>/proposition-commerciale/", v.proposition_commerciale, name="annexes_proposition"),
    path("<int:pk>/proposition-commerciale/generer/", v.generer, name="annexes_generer"),
    path("<int:pk>/proposition-commerciale/tex/", v.source, name="annexes_tex"),
    path("<int:pk>/proposition-commerciale/retirer/", v.retirer, name="annexes_retirer"),
    path("annexes/<int:pk>/", v.telecharger, name="annexes_fichier"),
    path("annexes/<int:pk>/modifier/", v.modifier, name="annexes_modifier"),
]
