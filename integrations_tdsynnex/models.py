from django.db import models
from django.utils.translation import gettext_lazy as _


class CommandeTDSynnex(models.Model):
    """Commande passée chez TD SYNNEX (StreamOne Ion), recopiée par la synchro « commandes ».

    Le catalogue n'est jamais copié en base : il se consulte en direct. Les commandes, elles, sont
    gardées pour le suivi et pour la fiche client (client final rattaché via LienExterne genre « client »).
    """
    STATUTS = [("brouillon", _("Brouillon")), ("envoyee", _("Envoyée")), ("en_traitement", _("En traitement")),
               ("livree", _("Livrée")), ("annulee", _("Annulée")), ("autre", _("Autre"))]
    # Statuts de l'API Ion → statuts du PSA.
    CORRESPONDANCE = {"draft": "brouillon", "submitted": "envoyee", "processing": "en_traitement",
                      "completed": "livree", "cancelled": "annulee", "canceled": "annulee"}

    id_externe = models.CharField(_("numéro TD SYNNEX"), max_length=100, unique=True)
    client_externe = models.CharField(_("client final TD SYNNEX"), max_length=100, blank=True, db_index=True)
    client = models.ForeignKey("clients.Client", null=True, blank=True, on_delete=models.SET_NULL,
                               related_name="commandes_tdsynnex")
    statut = models.CharField(max_length=20, choices=STATUTS, default="autre")
    statut_distant = models.CharField(_("statut TD SYNNEX"), max_length=50, blank=True)
    total = models.DecimalField(max_digits=12, decimal_places=2, null=True, blank=True)
    devise = models.CharField(max_length=3, default="EUR")
    lignes = models.JSONField(default=list, blank=True)
    note = models.TextField(blank=True)
    passee_le = models.DateTimeField(_("passée le"), null=True, blank=True)
    maj_distante_le = models.DateTimeField(_("modifiée chez TD SYNNEX le"), null=True, blank=True)
    vu_le = models.DateTimeField(_("dernière synchro"), auto_now=True)

    class Meta:
        ordering = ["-passee_le", "-id"]
        verbose_name = _("commande TD SYNNEX")
        verbose_name_plural = _("commandes TD SYNNEX")

    def __str__(self):
        return str(_("Commande TD SYNNEX %(id_externe)s") % {"id_externe": self.id_externe})

    @classmethod
    def statut_de(cls, distant):
        return cls.CORRESPONDANCE.get((distant or "").strip().lower(), "autre")

    @property
    def nb_articles(self):
        return sum(int(l.get("quantite") or 0) for l in self.lignes)
