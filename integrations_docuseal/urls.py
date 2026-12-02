from django.urls import path

from . import views

urlpatterns = [
    path("", views.signatures, name="docuseal_signatures"),
    path("devis/<int:pk>/preparer/", views.preparer, name="docuseal_preparer"),
    path("devis/<int:pk>/envoyer/", views.envoyer, name="docuseal_envoyer"),
    path("devis/<int:pk>/actualiser/", views.actualiser, name="docuseal_actualiser"),
    path("devis/<int:pk>/annuler/", views.annuler, name="docuseal_annuler"),
    path("devis/<int:pk>/signe/", views.document_signe, name="docuseal_document"),
    # Sans connexion : lues par Sign (adresse temporaire du PDF, événements signés par un secret).
    path("pdf/<str:jeton>/", views.pdf_import, name="docuseal_pdf"),
    path("webhook/", views.webhook, name="docuseal_webhook"),
]
