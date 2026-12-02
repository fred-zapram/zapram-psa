"""/integrations/<code>/… : écrans propres à chaque connecteur (déclarés par Connecteur.urls)."""
from django.urls import include, path

from .registre import classes

urlpatterns = [path(f"{c.code}/", include(c.urls)) for c in classes() if c.urls]
