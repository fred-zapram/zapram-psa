from django.db import models
from django.utils.translation import gettext_lazy as _


class CommandeIngram(models.Model):
    """Commande passée chez Ingram Micro, recopiée par la synchro « Commandes et suivi ».

    Le catalogue n'est pas recopié : il est interrogé en direct (prix et stock changent sans cesse).
    Rattachement au client du PSA : code client (CUAAMM-XXXX) trouvé dans la référence de commande
    interne, sinon correspondance « client final » ↔ client tenue dans integrations.models.LienExterne.
    """
    STATUTS = [("ouverte", _("En cours")), ("fermee", _("Terminée")), ("annulee", _("Annulée"))]

    numero = models.CharField(_("n° de commande Ingram"), max_length=40, unique=True)
    date = models.DateTimeField(_("commandée le"), null=True, blank=True)
    reference = models.CharField(_("référence interne (bon de commande)"), max_length=100, blank=True)
    client_final = models.CharField(_("client final"), max_length=200, blank=True)
    client = models.ForeignKey("clients.Client", null=True, blank=True, on_delete=models.SET_NULL,
                               related_name="commandes_ingram")
    statut = models.CharField(max_length=10, choices=STATUTS, default="ouverte")
    statut_ingram = models.CharField(_("statut chez Ingram"), max_length=40, blank=True)
    fabricant = models.CharField(max_length=200, blank=True)
    total = models.DecimalField(_("total HT"), max_digits=12, decimal_places=2, null=True, blank=True)
    devise = models.CharField(max_length=3, default="EUR")
    lignes = models.JSONField(default=list, blank=True)
    suivis = models.JSONField(_("numéros de suivi"), default=list, blank=True)
    detail_le = models.DateTimeField(_("détail lu le"), null=True, blank=True)
    vu_le = models.DateTimeField(_("vue chez Ingram le"), null=True, blank=True)
    modifie_le = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["-date", "-numero"]
        verbose_name = _("commande Ingram Micro")
        verbose_name_plural = _("commandes Ingram Micro")

    def __str__(self):
        return f"Ingram {self.numero}"

    @property
    def ton(self):
        return {"ouverte": "info", "fermee": "ok", "annulee": "neutre"}[self.statut]
