from django.urls import path

from . import views, views_finance

urlpatterns = [
    path("factures/", views.factures, name="pennylane_factures"),
    path("clients/", views.clients, name="pennylane_clients"),
    path("clients/lien/<int:lien_pk>/", views.rattacher, name="pennylane_rattacher"),
    path("clients/<int:pk>/envoyer/", views.envoyer_client, name="pennylane_envoyer_client"),
    path("propositions/<int:pk>/devis/", views.envoyer_proposition, name="pennylane_devis"),
    path("documents/<int:pk>/pdf/", views.pdf, name="pennylane_pdf"),
    # Option « pennylane » de PSA_OPTIONS (404 sans elle)
    path("tresorerie/", views_finance.tresorerie, name="pennylane_tresorerie"),
    path("achats/", views_finance.achats, name="pennylane_achats"),
    path("comptabilite/", views_finance.comptabilite, name="pennylane_comptabilite"),
    path("comptabilite/fec/", views_finance.demander_fec, name="pennylane_demander_fec"),
    path("comptabilite/fec/<int:pk>/", views_finance.telecharger_fec, name="pennylane_telecharger_fec"),
    path("clients/<int:pk>/mandat/", views_finance.demander_mandat, name="pennylane_demander_mandat"),
]
