from django.db import models
from django.utils.translation import gettext_lazy as _


class AbonnementPax8(models.Model):
    """Abonnement (licence cloud) d'un client chez Pax8, recopié par la synchro « abonnements ».

    Le catalogue n'est jamais copié : il se consulte en direct. La société Pax8 est rattachée à un
    client du PSA par un LienExterne (integration « pax8 », genre « client »).
    """
    STATUTS = {"Active": ("ok", _("Actif")), "Cancelled": ("neutre", _("Résilié")), "PendingManual": ("attention", _("En attente")),
               "PendingAutomated": ("attention", _("En attente")), "PendingCancel": ("attention", _("Résiliation demandée")),
               "WaitingForDetails": ("attention", _("Infos attendues")), "Trial": ("info", _("Essai")),
               "Converted": ("neutre", _("Converti")), "PendingApproval": ("attention", _("À approuver")),
               "PendingMigration": ("attention", "Migration"), "Inactive": ("neutre", "Inactif")}
    TERMES = {"Monthly": _("Mensuel"), "Annual": _("Annuel"), "2-Year": _("2 ans"), "3-Year": _("3 ans"),
              "One-Time": _("Unique"), "Trial": _("Essai"), "Activation": "Activation"}

    id_externe = models.CharField(_("identifiant Pax8"), max_length=64, unique=True)
    societe_externe = models.CharField(_("société Pax8"), max_length=64, db_index=True)
    client = models.ForeignKey("clients.Client", null=True, blank=True, on_delete=models.SET_NULL,
                               related_name="abonnements_pax8")
    produit_id = models.CharField(max_length=64, blank=True)
    produit = models.CharField(max_length=255, blank=True)
    quantite = models.DecimalField(_("quantité"), max_digits=12, decimal_places=2, default=0)
    statut = models.CharField(max_length=30, blank=True)
    terme = models.CharField("facturation", max_length=20, blank=True)
    prix = models.DecimalField(_("prix de vente unitaire"), max_digits=12, decimal_places=2, null=True, blank=True)
    cout = models.DecimalField(_("coût d'achat unitaire"), max_digits=12, decimal_places=2, null=True, blank=True)
    devise = models.CharField(max_length=3, default="EUR")
    debut = models.DateField(_("début"), null=True, blank=True)
    fin = models.DateField(null=True, blank=True)
    fin_engagement = models.DateField(_("fin d'engagement"), null=True, blank=True)
    vu_le = models.DateTimeField(_("dernière synchro"), auto_now=True)

    class Meta:
        ordering = ["produit", "id"]
        verbose_name = _("abonnement Pax8")
        verbose_name_plural = _("abonnements Pax8")

    def __str__(self):
        return f"{self.produit} × {self.quantite:g}"

    @property
    def statut_affiche(self):
        return self.STATUTS.get(self.statut, ("neutre", self.statut or "Inconnu"))

    @property
    def terme_affiche(self):
        return self.TERMES.get(self.terme, self.terme)

    @property
    def actif(self):
        return self.statut in ("Active", "Trial")

    @property
    def cout_total(self):
        return self.cout * self.quantite if self.cout is not None else None
