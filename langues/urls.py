from django.urls import path

from . import views

urlpatterns = [
    path("", views.choisir, name="langue_choisir"),
]
