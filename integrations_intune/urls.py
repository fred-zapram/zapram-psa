from django.urls import path

from . import views

urlpatterns = [
    path("", views.locataires_vue, name="intune_locataires"),
    path("ajouter/", views.ajouter, name="intune_ajouter"),
    path("<int:pk>/retirer/", views.retirer, name="intune_retirer"),
    path("actualiser/", views.actualiser, name="intune_actualiser"),
]
