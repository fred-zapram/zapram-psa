from datetime import date, timedelta

from django.db import models
from django.utils.translation import gettext_lazy as _
from django.utils.translation import gettext_lazy


class ProduitInfomaniak(models.Model):
    """Produit Infomaniak (domaine, hébergement, messagerie, kSuite…) recopié par la synchro « produits ».

    Le compte Infomaniak (organisation) qui porte le produit est rattaché à un client du PSA par un
    LienExterne (integration « infomaniak », genre « compte »).
    """
    SERVICES = {"domain": _("Domaine"), "hosting": gettext_lazy("Hébergement web"), "email_hosting": _("Messagerie"),
                "drive": "kDrive", "ksuite": "kSuite", "vps": gettext_lazy("Serveur cloud"), "public_cloud": gettext_lazy("Public Cloud"),
                "swiss_backup": gettext_lazy("Swiss Backup"), "dedicated_server": gettext_lazy("Serveur dédié"), "certificate": gettext_lazy("Certificat SSL"),
                "nas": "NAS", "radio": "Radio", "video": "Vidéo", "newsletter": "Newsletter", "kchat": "kChat",
                "kmeet": "kMeet", "housing": "Housing", "jelastic": "Jelastic", "web_hosting": gettext_lazy("Hébergement web")}

    id_externe = models.CharField(_("identifiant Infomaniak"), max_length=64, unique=True)
    compte_externe = models.CharField(_("compte Infomaniak"), max_length=64, blank=True, db_index=True)
    client = models.ForeignKey("clients.Client", null=True, blank=True, on_delete=models.SET_NULL,
                               related_name="produits_infomaniak")
    service = models.CharField(max_length=40, blank=True)
    nom = models.CharField(max_length=255, blank=True)
    nom_interne = models.CharField(max_length=255, blank=True)
    expire_le = models.DateField(_("échéance"), null=True, blank=True)
    vu_le = models.DateTimeField(_("dernière synchro"), auto_now=True)

    class Meta:
        ordering = ["service", "nom", "id"]
        verbose_name = _("produit Infomaniak")
        verbose_name_plural = _("produits Infomaniak")

    def __str__(self):
        return self.nom or self.nom_interne or self.id_externe

    @property
    def service_affiche(self):
        return self.SERVICES.get(self.service, self.service.replace("_", " ").capitalize() or "Produit")

    @property
    def etat(self):
        """(ton de pastille, libellé) selon l'échéance, ou None s'il n'y a rien à signaler."""
        if not self.expire_le:
            return None
        aujourd_hui = date.today()
        if self.expire_le < aujourd_hui:
            return "alerte", "Expiré"
        if self.expire_le <= aujourd_hui + timedelta(days=30):
            return "attention", _("Expire bientôt")
        return None
