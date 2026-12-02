from django.urls import path

from . import views

urlpatterns = [
    path("ticket/<int:numero>/", views.visio_ticket, name="visio_ticket"),
]
