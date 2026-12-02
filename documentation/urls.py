from django.urls import path

from . import views as v

urlpatterns = [
    path("", v.liste, name="doc_liste"),
    path("journal/", v.journal, name="doc_journal"),
    path("<int:pk>/", v.edition, name="doc_edition"),
    path("<int:pk>/site/", v.ajouter_site, name="doc_ajouter_site"),
    path("<int:pk>/secrets/", v.secrets, name="doc_secrets"),
    path("<int:pk>/secrets/<str:element_id>/", v.lire_secret, name="doc_lire_secret"),
    path("<int:pk>/generer/", v.generer, name="doc_generer"),
    path("<int:pk>/deposer/", v.deposer, name="doc_deposer"),
    path("<int:pk>/pdf/", v.pdf, name="doc_pdf"),
    path("<int:pk>/reglages/", v.reglages, name="doc_reglages"),
]
