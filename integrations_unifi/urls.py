from django.urls import path

from . import views

urlpatterns = [
    path("", views.sites, name="unifi_sites"),
    path("rattacher/<int:pk>/", views.rattacher, name="unifi_rattacher"),
    path("actualiser/", views.actualiser, name="unifi_actualiser"),
]
