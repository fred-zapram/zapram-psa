from django.urls import path

from . import views as v

urlpatterns = [
    path("", v.recapitulatif, name="installation"),
    path("fin/", v.fin, name="installation_fin"),
    path("plus-tard/", v.plus_tard, name="installation_plus_tard"),
    path("<slug:code>/", v.etape, name="installation_etape"),
]
