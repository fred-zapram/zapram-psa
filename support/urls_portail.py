"""Adresses du portail client (nom d'hôte SUPPORT_HOTE_PORTAIL)."""
from django.conf import settings
from django.urls import include, path

from installation import views as installation_vues

from . import portail as p
from . import public

urlpatterns = [
    # Logo importé dans l'assistant d'installation (en-tête du portail).
    path("installation/logo/<slug:cle>/", installation_vues.logo),
    path("", p.accueil, name="portail_accueil"),
    path("connexion/", p.connexion, name="portail_connexion"),
    path("deconnexion/", p.deconnexion, name="portail_deconnexion"),
    # Sans connexion : incident déposé avec son adresse mail, création de compte en autonomie.
    path("demande-sans-compte/", public.demande_sans_compte, name="portail_sans_compte"),
    path("demande-sans-compte/envoyee/", public.demande_envoyee, name="portail_sans_compte_envoyee"),
    path("inscription/", public.inscription, name="portail_inscription"),
    path("inscription/envoyee/", public.inscription_envoyee, name="portail_inscription_envoyee"),
    path("inscription/<str:jeton>/", public.inscription_confirmer, name="portail_inscription_confirmer"),
    path("demande/", p.nouveau, name="portail_nouveau"),
    path("nouvelle/", p.demandes, name="portail_demandes"),
    path("nouvelle/rendez-vous/", p.rdv_commercial, name="portail_rdv_commercial"),
    path("nouvelle/<slug:code>/", p.changement, name="portail_changement"),
    path("devis-et-factures/", p.documents, name="portail_documents"),
    path("devis/<int:pk>/pdf/", p.devis_pdf, name="portail_devis_pdf"),
    path("factures/<int:pk>/pdf/", p.facture_pdf, name="portail_facture_pdf"),
    path("tickets/<int:numero>/rdv/", p.rdv_support, name="portail_rdv_support"),
    path("tickets/<int:numero>/", p.ticket, name="portail_ticket"),
    path("tickets/<int:numero>/resolu/", p.resolu, name="portail_resolu"),
    path("tickets/<int:numero>/avis/", p.avis, name="portail_avis"),
    path("fichiers/<int:pk>/", p.fichier, name="portail_fichier"),
    path("aide/", p.aide, name="portail_aide"),
    path("preferences/langue/", include("langues.urls")),
    path("aide/suggestions/", p.suggestions, name="portail_suggestions"),
    path("aide/<slug:slug>/", p.article, name="portail_article"),
]

if settings.SUPPORT_OIDC_ACTIVE:
    from .oidc import PortailConnexionView, PortailRetourView
    urlpatterns += [
        path("oidc/authenticate/", PortailConnexionView.as_view(), name="oidc_authentication_init"),
        path("oidc/callback/", PortailRetourView.as_view(), name="oidc_authentication_callback"),
    ]
