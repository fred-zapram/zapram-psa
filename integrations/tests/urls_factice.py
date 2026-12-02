from django.http import HttpResponse
from django.urls import path

urlpatterns = [path("", lambda request: HttpResponse("écran factice"), name="factice_accueil")]
