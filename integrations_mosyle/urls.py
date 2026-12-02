from django.urls import path

from . import views

urlpatterns = [
    path("clients/<int:pk>/lien/", views.lien, name="mosyle_lien"),
    path("clients/<int:pk>/synchroniser/", views.synchroniser_client, name="mosyle_synchroniser"),
]
