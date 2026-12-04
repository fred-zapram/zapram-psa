"""Appareils gérés par Microsoft Intune, par locataire Microsoft 365 (Entra ID) des clients.

Le locataire d'un client est un lien externe générique (integrations.LienExterne, genre « locataire »,
id_externe = ID du locataire) : c'est là que se pose le rattachement locataire → client.
Intune reste la source : la liste est remplacée à chaque synchronisation.
"""
from django.db import models
from django.utils import timezone

from integrations.models import LienExterne
from django.utils.translation import gettext_lazy as _

CODE = "intune"
GENRE = "locataire"


def locataires():
    return LienExterne.objects.filter(integration=CODE, genre=GENRE)


class AppareilIntune(models.Model):
    uid = models.CharField(max_length=64, unique=True)
    locataire = models.ForeignKey(LienExterne, on_delete=models.CASCADE, related_name="appareils_intune")
    nom = models.CharField(max_length=200)
    systeme = models.CharField(_("système"), max_length=50, blank=True)
    version_systeme = models.CharField("version", max_length=50, blank=True)
    fabricant = models.CharField(max_length=100, blank=True)
    modele = models.CharField(_("modèle"), max_length=200, blank=True)
    numero_serie = models.CharField(_("numéro de série"), max_length=100, blank=True)
    utilisateur = models.CharField(max_length=200, blank=True)
    utilisateur_email = models.CharField(_("e-mail de l'utilisateur"), max_length=254, blank=True)
    conformite = models.CharField(_("conformité"), max_length=30, blank=True)
    chiffre = models.BooleanField(_("chiffré"), default=False)
    dernier_contact = models.DateTimeField(_("dernière synchro Intune"), null=True, blank=True)
    relu_le = models.DateTimeField(_("relu le"), auto_now=True)

    class Meta:
        ordering = ["nom"]
        verbose_name = _("appareil Intune")
        verbose_name_plural = _("appareils Intune")

    def __str__(self):
        return self.nom

    CONFORMITE = {"compliant": ("ok", _("Conforme")), "noncompliant": ("alerte", _("Non conforme")),
                  "inGracePeriod": ("attention", _("Délai de grâce")), "conflict": ("attention", _("Conflit")),
                  "error": ("alerte", _("Erreur")), "configManager": ("neutre", _("Configuration Manager")),
                  "unknown": ("neutre", "Inconnue")}

    @property
    def conformite_affichee(self):
        return self.CONFORMITE.get(self.conformite, ("neutre", self.conformite or "Inconnue"))

    @property
    def silencieux(self):
        """Pas de synchro avec Intune depuis plus de 30 jours."""
        return bool(self.dernier_contact and (timezone.now() - self.dernier_contact).days > 30)
