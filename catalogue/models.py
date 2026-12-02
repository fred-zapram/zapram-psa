"""Catalogue des articles vendus : produits (matériel, licences) et services.

Socle minimal du module Produits/Services, rempli à la main ou par l'import CSV
(Réglages > Importation). Le catalogue des prestations du module commercial reste
en place pour les propositions ; les deux seront rapprochés avec le module complet.
"""
from decimal import Decimal

from django.db import IntegrityError, models, transaction
from django.db.models import IntegerField, Max
from django.db.models.functions import Cast, Substr


class Article(models.Model):
    class Type(models.TextChoices):
        PRODUIT = "produit", "Produit"
        SERVICE = "service", "Service"

    class Unite(models.TextChoices):
        PIECE = "piece", "pièce"
        HEURE = "heure", "heure"
        JOUR = "jour", "jour"
        FORFAIT = "forfait", "forfait"
        MOIS = "mois", "mois"
        AN = "an", "an"
        POSTE_MOIS = "poste_mois", "poste / mois"
        UTILISATEUR_MOIS = "utilisateur_mois", "utilisateur / mois"

    type = models.CharField(max_length=8, choices=Type.choices, default=Type.PRODUIT)
    reference = models.CharField(
        "référence", max_length=40, unique=True, blank=True,
        help_text="Référence interne. Laissée vide, elle est attribuée automatiquement (ART-00001).")
    libelle = models.CharField("libellé", max_length=200)
    description = models.TextField(blank=True)
    marque = models.CharField(max_length=100, blank=True)
    reference_fabricant = models.CharField("référence fabricant", max_length=80, blank=True)
    ean = models.CharField("code EAN", max_length=14, blank=True)
    fournisseur = models.CharField(max_length=100, blank=True)
    prix_achat_ht = models.DecimalField("prix d'achat HT (€)", max_digits=10, decimal_places=2, null=True, blank=True)
    prix_vente_ht = models.DecimalField("prix de vente HT (€)", max_digits=10, decimal_places=2, null=True, blank=True)
    taux_tva = models.DecimalField("TVA (%)", max_digits=4, decimal_places=2, default=Decimal("20.00"))
    unite = models.CharField("unité", max_length=16, choices=Unite.choices, default=Unite.PIECE)
    recurrent = models.BooleanField("récurrent", default=False, help_text="Facturé chaque mois ou chaque année.")
    actif = models.BooleanField(default=True)
    cree_le = models.DateTimeField("créé le", auto_now_add=True)
    modifie_le = models.DateTimeField("modifié le", auto_now=True)

    class Meta:
        ordering = ["libelle"]
        verbose_name = "article"
        verbose_name_plural = "catalogue des articles"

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
        for _ in range(5):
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
        raise IntegrityError("Impossible d'attribuer une référence d'article unique.")
