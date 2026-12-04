"""Catalogue des articles vendus : produits (matériel, licences) et services.

Socle minimal du module Produits/Services, rempli à la main ou par l'import CSV
(Réglages > Importation). Le catalogue des prestations du module commercial reste
en place pour les propositions ; les deux seront rapprochés avec le module complet.
"""
from decimal import Decimal

from django.db import IntegrityError, models, transaction
from django.db.models import IntegerField, Max
from django.db.models.functions import Cast, Substr
from django.utils.translation import gettext as _, gettext_lazy


class Article(models.Model):
    class Type(models.TextChoices):
        PRODUIT = "produit", gettext_lazy("Produit")
        SERVICE = "service", gettext_lazy("Service")

    class Unite(models.TextChoices):
        PIECE = "piece", gettext_lazy("pièce")
        HEURE = "heure", "heure"
        JOUR = "jour", "jour"
        FORFAIT = "forfait", "forfait"
        MOIS = "mois", "mois"
        AN = "an", "an"
        POSTE_MOIS = "poste_mois", gettext_lazy("poste / mois")
        UTILISATEUR_MOIS = "utilisateur_mois", gettext_lazy("utilisateur / mois")

    type = models.CharField(max_length=8, choices=Type.choices, default=Type.PRODUIT)
    reference = models.CharField(
        gettext_lazy("référence"), max_length=40, unique=True, blank=True,
        help_text=gettext_lazy("Référence interne. Laissée vide, elle est attribuée automatiquement (ART-00001)."))
    libelle = models.CharField(gettext_lazy("libellé"), max_length=200)
    description = models.TextField(blank=True)
    marque = models.CharField(max_length=100, blank=True)
    reference_fabricant = models.CharField(gettext_lazy("référence fabricant"), max_length=80, blank=True)
    ean = models.CharField(gettext_lazy("code EAN"), max_length=14, blank=True)
    fournisseur = models.CharField(max_length=100, blank=True)
    prix_achat_ht = models.DecimalField(gettext_lazy("prix d'achat HT (€)"), max_digits=10, decimal_places=2, null=True, blank=True)
    prix_vente_ht = models.DecimalField(gettext_lazy("prix de vente HT (€)"), max_digits=10, decimal_places=2, null=True, blank=True)
    taux_tva = models.DecimalField(gettext_lazy("TVA (%)"), max_digits=4, decimal_places=2, default=Decimal("20.00"))
    unite = models.CharField(gettext_lazy("unité"), max_length=16, choices=Unite.choices, default=Unite.PIECE)
    recurrent = models.BooleanField(gettext_lazy("récurrent"), default=False, help_text=gettext_lazy("Facturé chaque mois ou chaque année."))
    actif = models.BooleanField(default=True)
    cree_le = models.DateTimeField(gettext_lazy("créé le"), auto_now_add=True)
    modifie_le = models.DateTimeField(gettext_lazy("modifié le"), auto_now=True)

    class Meta:
        ordering = ["libelle"]
        verbose_name = "article"
        verbose_name_plural = gettext_lazy("catalogue des articles")

    def __str__(self):
        return f"{self.reference} · {self.libelle}" if self.reference else self.libelle

    @property
    def marge(self):
        if self.prix_achat_ht is None or self.prix_vente_ht is None:
            return None
        return self.prix_vente_ht - self.prix_achat_ht

    @property
    def prix_vente_ttc(self):
        if self.prix_vente_ht is None:
            return None
        return (self.prix_vente_ht * (1 + self.taux_tva / 100)).quantize(Decimal("0.01"))

    def save(self, *args, **kwargs):
        if self.reference:
            return super().save(*args, **kwargs)
        for _x in range(5):
            dernier = (Article.objects.filter(reference__regex=r"^ART-[0-9]+$")
                       .aggregate(n=Max(Cast(Substr("reference", 5), IntegerField())))["n"] or 0)
            self.reference = f"ART-{dernier + 1:05d}"
            try:
                with transaction.atomic():
                    return super().save(*args, **kwargs)
            except IntegrityError:
                if not Article.objects.filter(reference=self.reference).exclude(pk=self.pk).exists():
                    raise
                self.reference = ""
        raise IntegrityError(_("Impossible d'attribuer une référence d'article unique."))
