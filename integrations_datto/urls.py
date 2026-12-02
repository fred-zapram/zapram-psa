from django.urls import path

from . import views

urlpatterns = [
    path("sites/", views.sites_vue, name="datto_sites"),
    path("sites/<int:pk>/client/", views.rattacher, name="datto_rattacher"),
    path("alertes/", views.alertes_vue, name="datto_alertes"),
]
