from django.urls import path

from visio import views as visio

from . import views as v

urlpatterns = [
    path("", v.liste, name="bons_commande"),
    path("<int:pk>/", v.fiche, name="bon_commande"),
    path("<int:pk>/modifier/", v.modifier, name="bon_commande_modifier"),
    path("<int:pk>/statut/", v.changer_statut, name="bon_commande_statut"),
    path("<int:pk>/rdv/proposer/", v.proposer_rdv, name="bon_commande_rdv_proposer"),
    path("<int:pk>/rdv/planifier/", v.planifier_rdv, name="bon_commande_rdv_planifier"),
    path("rdv/<int:pk>/annuler/", v.annuler_rdv, name="rdv_annuler"),
    path("rdv/<int:pk>/visio/", visio.visio_rdv, name="rdv_visio"),
    path("depuis-devis/<int:proposition_pk>/", v.depuis_devis, name="bon_commande_depuis_devis"),
    # Appelé par cal.diy, sans session : authentifié par la signature HMAC.
    path("caldiy/webhook/", v.webhook_caldiy, name="caldiy_webhook"),
]
