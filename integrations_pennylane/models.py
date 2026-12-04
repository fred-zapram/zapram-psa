"""Copie locale des devis et factures Pennylane.

Pennylane fait foi pour la facturation : le PSA garde seulement de quoi afficher la fiche client
(montants, statuts, reste à payer) sans appeler l'API à chaque page. Le lien du PDF expire au bout
de 30 minutes chez Pennylane : il est redemandé à chaque ouverture et jamais enregistré.

La correspondance client PSA ↔ client Pennylane est un integrations.models.LienExterne
(integration="pennylane", genre="client", id_externe = identifiant Pennylane,
donnees = {"type": "company" | "individual", "reference": external_reference, "siren": reg_no}).
"""
from django.db import models

from clients.models import Client
from commercial.models import Proposition
from django.utils.translation import gettext_lazy as _


class Document(models.Model):
    """Devis ou facture client lu dans Pennylane."""

    class Genre(models.TextChoices):
        DEVIS = "devis", _("Devis")
        FACTURE = "facture", _("Facture")

    genre = models.CharField(max_length=7, choices=Genre.choices)
    pennylane_id = models.PositiveBigIntegerField(_("identifiant Pennylane"))
    client = models.ForeignKey(Client, on_delete=models.SET_NULL, null=True, blank=True,
                               related_name="documents_pennylane")
    pennylane_client_id = models.PositiveBigIntegerField(_("client Pennylane"), null=True, blank=True)
    proposition = models.ForeignKey(Proposition, on_delete=models.SET_NULL, null=True, blank=True,
                                    related_name="documents_pennylane")
    numero = models.CharField(_("numéro"), max_length=60, blank=True)
    libelle = models.CharField(_("libellé"), max_length=300, blank=True)
    date = models.DateField(null=True, blank=True)
    echeance = models.DateField(_("échéance"), null=True, blank=True)
    statut = models.CharField(max_length=30, blank=True)
    montant_ht = models.DecimalField(_("montant HT"), max_digits=12, decimal_places=2, null=True, blank=True)
    montant_ttc = models.DecimalField(_("montant TTC"), max_digits=12, decimal_places=2, null=True, blank=True)
    reste_ttc = models.DecimalField(_("reste à payer TTC"), max_digits=12, decimal_places=2, null=True, blank=True)
    brouillon = models.BooleanField(default=False)
    payee = models.BooleanField(_("payée"), default=False)
    reference = models.CharField(_("référence externe"), max_length=100, blank=True)
    modifie_chez_pennylane = models.DateTimeField(null=True, blank=True)
    lu_le = models.DateTimeField(_("lu le"), auto_now=True)

    class Meta:
        ordering = ["-date", "-pennylane_id"]
        constraints = [models.UniqueConstraint(fields=["genre", "pennylane_id"], name="pennylane_document_unique")]
        verbose_name = _("document Pennylane")
        verbose_name_plural = _("documents Pennylane")

    def __str__(self):
        return f"{self.get_genre_display()} {self.numero or self.pennylane_id}"

    # Statuts Pennylane → (libellé, ton de pastille du PSA)
    STATUTS = {
        # Devis
        "pending": (_("En attente"), "info"), "accepted": (_("Accepté"), "ok"), "denied": (_("Refusé"), "alerte"),
        "invoiced": ("Facturé", "ok"), "expired": ("Expiré", "neutre"),
        # Factures
        "draft": (_("Brouillon"), "neutre"), "upcoming": (_("À échoir"), "info"), "late": (_("En retard"), "alerte"),
        "paid": (_("Payée"), "ok"), "partially_paid": (_("Payée en partie"), "attention"),
        "cancelled": (_("Annulée"), "neutre"), "partially_cancelled": (_("Annulée en partie"), "neutre"),
        "credit_note": ("Avoir", "neutre"), "incomplete": ("Incomplète", "attention"),
        "archived": ("Archivée", "neutre"), "proforma": ("Proforma", "neutre"),
    }

    @property
    def statut_lisible(self):
        return self.STATUTS.get(self.statut, (self.statut or "—", "neutre"))[0]

    @property
    def statut_ton(self):
        return self.STATUTS.get(self.statut, ("", "neutre"))[1]

    @property
    def en_retard(self):
        return self.statut == "late"
