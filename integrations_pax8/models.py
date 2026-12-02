from django.db import models


class AbonnementPax8(models.Model):
    """Abonnement (licence cloud) d'un client chez Pax8, recopié par la synchro « abonnements ».

    Le catalogue n'est jamais copié : il se consulte en direct. La société Pax8 est rattachée à un
    client du PSA par un LienExterne (integration « pax8 », genre « client »).
    """
    STATUTS = {"Active": ("ok", "Actif"), "Cancelled": ("neutre", "Résilié"), "PendingManual": ("attention", "En attente"),
               "PendingAutomated": ("attention", "En attente"), "PendingCancel": ("attention", "Résiliation demandée"),
               "WaitingForDetails": ("attention", "Infos attendues"), "Trial": ("info", "Essai"),
               "Converted": ("neutre", "Converti"), "PendingApproval": ("attention", "À approuver"),
               "PendingMigration": ("attention", "Migration"), "Inactive": ("neutre", "Inactif")}
    TERMES = {"Monthly": "Mensuel", "Annual": "Annuel", "2-Year": "2 ans", "3-Year": "3 ans",
              "One-Time": "Unique", "Trial": "Essai", "Activation": "Activation"}

    id_externe = models.CharField("identifiant Pax8", max_length=64, unique=True)
    societe_externe = models.CharField("société Pax8", max_length=64, db_index=True)
    client = models.ForeignKey("clients.Client", null=True, blank=True, on_delete=models.SET_NULL,
                               related_name="abonnements_pax8")
    produit_id = models.CharField(max_length=64, blank=True)
    produit = models.CharField(max_length=255, blank=True)
    quantite = models.DecimalField("quantité", max_digits=12, decimal_places=2, default=0)
    statut = models.CharField(max_length=30, blank=True)
    terme = models.CharField("facturation", max_length=20, blank=True)
    prix = models.DecimalField("prix de vente unitaire", max_digits=12, decimal_places=2, null=True, blank=True)
    cout = models.DecimalField("coût d'achat unitaire", max_digits=12, decimal_places=2, null=True, blank=True)
    devise = models.CharField(max_length=3, default="EUR")
    debut = models.DateField("début", null=True, blank=True)
    fin = models.DateField(null=True, blank=True)
    fin_engagement = models.DateField("fin d'engagement", null=True, blank=True)
    vu_le = models.DateTimeField("dernière synchro", auto_now=True)

    class Meta:
        ordering = ["produit", "id"]
        verbose_name = "abonnement Pax8"
        verbose_name_plural = "abonnements Pax8"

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
