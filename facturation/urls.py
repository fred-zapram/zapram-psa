from django.urls import path

from . import views

urlpatterns = [
    path("", views.liste, name="facturation"),
    path("devis/<int:prop_pk>/ouvrir/", views.ouvrir, name="facturation_ouvrir"),
    path("echeanciers/<int:pk>/", views.echeancier, name="echeancier"),
    path("echeanciers/<int:pk>/preparer/", views.preparer, name="echeancier_preparer"),
    path("mensualites/", views.mensualites, name="facturation_mensualites"),
    path("tickets/", views.tickets, name="facturation_tickets"),
    path("tickets/preparer/", views.tickets_preparer, name="facturation_tickets_preparer"),
    path("factures/<int:pk>/", views.facture, name="facture"),
    path("factures/<int:pk>/modifier/", views.facture_modifier, name="facture_modifier"),
    path("factures/<int:pk>/action/", views.facture_action, name="facture_action"),
]
