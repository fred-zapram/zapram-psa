from django.urls import path

from . import views as v

urlpatterns = [
    path("demarrer/", v.demarrer, name="chrono_demarrer"),
    path("<int:pk>/pause/", v.pause, name="chrono_pause"),
    path("<int:pk>/reprendre/", v.reprendre, name="chrono_reprendre"),
    path("<int:pk>/arreter/", v.arreter, name="chrono_arreter"),
    path("<int:pk>/abandonner/", v.abandonner, name="chrono_abandonner"),
]
