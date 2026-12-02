from django.urls import path

from . import views as v

urlpatterns = [
    path("clients/<int:pk>/parc/", v.parc_client, name="parc_client"),
    path("clients/<int:pk>/parc/actualiser/", v.parc_actualiser, name="parc_actualiser"),
    path("clients/<int:pk>/parc/ajouter/", v.appareil_formulaire, name="parc_ajouter"),
    path("clients/<int:pk>/parc/<int:appareil_pk>/", v.appareil_formulaire, name="parc_appareil"),
    path("clients/<int:pk>/parc/<int:appareil_pk>/contact/", v.appareil_creer_contact, name="parc_creer_contact"),
    path("contrats/<int:pk>/perimetre/", v.perimetre, name="contrat_perimetre"),
]
