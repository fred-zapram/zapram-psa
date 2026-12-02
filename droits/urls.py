from django.urls import path

from . import views as v

urlpatterns = [
    path("droits/", v.droits, name="droits"),
    path("droits/synchroniser/", v.synchroniser_vue, name="droits_synchroniser"),
]
