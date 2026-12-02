"""Appareils Apple gérés par Jamf Pro, rangés par site Jamf.

Un site Jamf = un client : lien externe générique (integrations.LienExterne, genre « site »).
Rattachement par le code client (CUAAMM-XXXX) dans le nom du site, ou à la main dans l'écran « Sites ».
"""
from django.db import models
from django.utils import timezone

from integrations.models import LienExterne

CODE = "jamf"
GENRE = "site"


def sites():
    return LienExterne.objects.filter(integration=CODE, genre=GENRE)


class AppareilJamf(models.Model):
    class Type(models.TextChoices):
        ORDINATEUR = "ordinateur", "Mac"
        MOBILE = "mobile", "iPhone ou iPad"

    uid = models.CharField(max_length=64, unique=True, help_text="« c-<id> » pour un Mac, « m-<id> » pour un mobile.")
    site = models.ForeignKey(LienExterne, on_delete=models.SET_NULL, null=True, blank=True,
                             related_name="appareils_jamf")
    type = models.CharField(max_length=12, choices=Type.choices)
    nom = models.CharField(max_length=200)
    modele = models.CharField("modèle", max_length=200, blank=True)
    numero_serie = models.CharField("numéro de série", max_length=100, blank=True)
    systeme = models.CharField("système", max_length=60, blank=True)
    utilisateur = models.CharField(max_length=200, blank=True)
    utilisateur_email = models.CharField("e-mail de l'utilisateur", max_length=254, blank=True)
    dernier_contact = models.DateTimeField("dernier inventaire", null=True, blank=True)
    relu_le = models.DateTimeField("relu le", auto_now=True)

    class Meta:
        ordering = ["nom"]
        verbose_name = "appareil Jamf"
        verbose_name_plural = "appareils Jamf"

    def __str__(self):
        return self.nom

    @property
    def silencieux(self):
        return bool(self.dernier_contact and (timezone.now() - self.dernier_contact).days > 30)
