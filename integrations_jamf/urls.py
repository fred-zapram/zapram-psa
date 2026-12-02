from django.urls import path

from . import views

urlpatterns = [
    path("", views.sites_vue, name="jamf_sites"),
    path("<int:pk>/client/", views.rattacher, name="jamf_rattacher"),
    path("actualiser/", views.actualiser, name="jamf_actualiser"),
]
