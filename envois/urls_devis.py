from django.urls import path

from . import views

urlpatterns = [
    path("<int:pk>/envoyer/", views.devis, name="devis_envoyer"),
]
