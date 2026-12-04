from django.conf import settings
from django.contrib import admin
from django.urls import include, path
from django.views.generic import RedirectView

from comptes.views import sante
from droits import views as droits_vues
from installation import views as installation_vues

admin.site.site_header = "Zapram PSA · administration"
admin.site.site_title = "Zapram PSA"
admin.site.index_title = "Réglages et données brutes"
admin.site.site_url = "/"

urlpatterns = [
    path("sante/", sante, name="sante"),
    # Une seule page de connexion : celle de l'espace de travail. /admin/login/ reste
    # l'adresse de retour après déconnexion déclarée dans Authentik.
    path("admin/login/", RedirectView.as_view(url="/connexion/", query_string=True, permanent=False)),
    path("admin/", admin.site.urls),
    path("support/", include("support.urls")),
    path("chrono/", include("chrono.urls")),
    path("documentation/", include("documentation.urls")),
    path("reglages/integrations/", include("integrations.urls_reglages")),
    path("reglages/importation/", include("importation.urls")),
    path("reglages/installation/", include("installation.urls")),
    path("installation/logo/<slug:cle>/", installation_vues.logo, name="installation_logo"),
    path("reglages/", include("droits.urls")),
    path("integrations/", include("integrations.urls")),
    path("commandes/", include("commandes.urls")),
    path("achats/", include("achats.urls")),
    path("facturation/", include("facturation.urls")),
    path("facturation/", include("envois.urls_factures")),
    path("projets/", include("projets.urls")),
    path("preferences/langue/", include("langues.urls")),
    path("preferences/menu/", droits_vues.menu_ordre, name="menu_ordre"),
    path("preferences/menu/replis/", droits_vues.menu_replis_enregistrer, name="menu_replis"),
    path("propositions/", include("annexes.urls")),
    path("propositions/", include("envois.urls_devis")),
    path("", include("parc.urls")),
    path("", include("espace.urls")),
]
if settings.OIDC_ACTIVE:
    urlpatterns.append(path("oidc/", include("mozilla_django_oidc.urls")))
