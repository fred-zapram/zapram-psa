from django.conf import settings
from django.db import models
from django.utils.translation import gettext_lazy as _

from integrations.chiffrement import chiffrer, dechiffrer


class CleUniFi(models.Model):
    """Clé d'API d'une organisation UniFi (Fabric), saisie à l'écran. Chiffrée, jamais réaffichée."""
    STATUTS = [("", _("Jamais vérifiée")), ("ok", _("Acceptée")), ("erreur", _("Refusée"))]

    libelle = models.CharField(_("organisation"), max_length=120)
    chiffree = models.TextField(_("clé chiffrée"))
    fin = models.CharField(_("fin de la clé"), max_length=8, blank=True)
    statut = models.CharField(_("vérification"), max_length=10, choices=STATUTS, default="", blank=True)
    message = models.CharField(_("dernier message"), max_length=500, blank=True)
    consoles = models.PositiveIntegerField(_("consoles"), default=0)
    sites = models.PositiveIntegerField(_("sites"), default=0)
    verifiee_le = models.DateTimeField(_("vérifiée le"), null=True, blank=True)
    ajoutee_le = models.DateTimeField(_("ajoutée le"), auto_now_add=True)
    ajoutee_par = models.ForeignKey(settings.AUTH_USER_MODEL, verbose_name=_("ajoutée par"), null=True, blank=True, on_delete=models.SET_NULL,
                                    related_name="+")

    class Meta:
        ordering = ["libelle", "pk"]
        verbose_name = _("clé d'API UniFi")
        verbose_name_plural = _("clés d'API UniFi")

    def __str__(self):
        return self.libelle

    @property
    def valeur(self):
        return dechiffrer(self.chiffree)

    @valeur.setter
    def valeur(self, cle):
        self.chiffree = chiffrer(cle)
        self.fin = cle[-4:]
