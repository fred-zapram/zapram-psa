from django.urls import path

from . import views

urlpatterns = [
    path("factures/<int:pk>/envoyer/", views.facture, name="facture_envoyer"),
]
