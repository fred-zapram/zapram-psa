from django.urls import include, path

from . import views as v
from .registre import classes

urlpatterns = [path(f"{c.code}/", include(c.urls_reglages)) for c in classes() if c.urls_reglages] + [
    path("", v.liste, name="integrations"),
    path("<slug:code>/", v.fiche, name="integration"),
    path("<slug:code>/interrupteur/", v.interrupteur, name="integration_interrupteur"),
    path("<slug:code>/tester/", v.tester_vue, name="integration_tester"),
    path("<slug:code>/synchroniser/<slug:action>/", v.synchroniser_vue, name="integration_synchroniser"),
    path("<slug:code>/journal/<int:pk>/", v.journal_ligne, name="integration_journal"),
]
