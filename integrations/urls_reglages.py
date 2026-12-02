from django.urls import path

from . import views as v

urlpatterns = [
    path("", v.liste, name="integrations"),
    path("<slug:code>/", v.fiche, name="integration"),
    path("<slug:code>/interrupteur/", v.interrupteur, name="integration_interrupteur"),
    path("<slug:code>/tester/", v.tester_vue, name="integration_tester"),
    path("<slug:code>/synchroniser/<slug:action>/", v.synchroniser_vue, name="integration_synchroniser"),
    path("<slug:code>/journal/<int:pk>/", v.journal_ligne, name="integration_journal"),
]
