from django.urls import path

from . import views

urlpatterns = [
    path("factures/", views.factures, name="pennylane_factures"),
    path("clients/", views.clients, name="pennylane_clients"),
    path("clients/lien/<int:lien_pk>/", views.rattacher, name="pennylane_rattacher"),
    path("clients/<int:pk>/envoyer/", views.envoyer_client, name="pennylane_envoyer_client"),
    path("propositions/<int:pk>/devis/", views.envoyer_proposition, name="pennylane_devis"),
    path("documents/<int:pk>/pdf/", views.pdf, name="pennylane_pdf"),
]
