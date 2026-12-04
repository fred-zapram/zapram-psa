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


# --- Finance (option « pennylane » de PSA_OPTIONS) -------------------------------------------------
# Copies de lecture : Pennylane fait foi pour la banque, les achats et la comptabilité. Les tables
# existent toujours (migrations appliquées) ; seuls les écrans et les synchros dépendent de l'option.

class CompteBancaire(models.Model):
    """Compte bancaire synchronisé dans Pennylane (solde lu à chaque synchro « Banque »)."""
    pennylane_id = models.PositiveBigIntegerField("identifiant Pennylane", unique=True)
    nom = models.CharField(max_length=200)
    devise = models.CharField(max_length=3, default="EUR")
    solde = models.DecimalField(max_digits=14, decimal_places=2, null=True, blank=True)
    modifie_chez_pennylane = models.DateTimeField(null=True, blank=True)
    lu_le = models.DateTimeField("lu le", auto_now=True)

    class Meta:
        ordering = ["nom"]
        verbose_name = "compte bancaire Pennylane"
        verbose_name_plural = "comptes bancaires Pennylane"

    def __str__(self):
        return self.nom


class Transaction(models.Model):
    """Opération bancaire comptabilisée dans Pennylane (fenêtre glissante, voir finance.JOURS_TRANSACTIONS)."""
    pennylane_id = models.PositiveBigIntegerField("identifiant Pennylane", unique=True)
    compte = models.ForeignKey(CompteBancaire, on_delete=models.SET_NULL, null=True, blank=True,
                               related_name="transactions")
    date = models.DateField()
    libelle = models.CharField("libellé", max_length=300, blank=True)
    montant = models.DecimalField(max_digits=14, decimal_places=2)
    devise = models.CharField(max_length=3, default="EUR")
    a_justifier = models.BooleanField("justificatif attendu", default=False)
    client = models.ForeignKey(Client, on_delete=models.SET_NULL, null=True, blank=True,
                               related_name="transactions_pennylane")
    pennylane_client_id = models.PositiveBigIntegerField(null=True, blank=True)
    pennylane_fournisseur_id = models.PositiveBigIntegerField(null=True, blank=True)
    lu_le = models.DateTimeField("lu le", auto_now=True)

    class Meta:
        ordering = ["-date", "-pennylane_id"]
        verbose_name = "transaction Pennylane"
        verbose_name_plural = "transactions Pennylane"

    def __str__(self):
        return f"{self.date} {self.libelle} {self.montant}"


class FactureFournisseur(models.Model):
    """Facture fournisseur (achat) lue dans Pennylane : montants, échéance et statut de paiement."""
    pennylane_id = models.PositiveBigIntegerField("identifiant Pennylane", unique=True)
    pennylane_fournisseur_id = models.PositiveBigIntegerField(null=True, blank=True)
    fournisseur = models.CharField("fournisseur", max_length=255, blank=True)
    siren = models.CharField("SIREN du fournisseur", max_length=9, blank=True, db_index=True)
    numero = models.CharField("numéro", max_length=100, blank=True)
    libelle = models.CharField("libellé", max_length=300, blank=True)
    date = models.DateField(null=True, blank=True)
    echeance = models.DateField("échéance", null=True, blank=True)
    montant_ht = models.DecimalField("montant HT", max_digits=12, decimal_places=2, null=True, blank=True)
    montant_ttc = models.DecimalField("montant TTC", max_digits=12, decimal_places=2, null=True, blank=True)
    reste_ttc = models.DecimalField("reste à payer TTC", max_digits=12, decimal_places=2, null=True, blank=True)
    statut_paiement = models.CharField(max_length=30, blank=True)
    payee = models.BooleanField("payée", default=False)
    rapprochee = models.BooleanField("rapprochée", default=False)
    modifie_chez_pennylane = models.DateTimeField(null=True, blank=True)
    lu_le = models.DateTimeField("lu le", auto_now=True)

    class Meta:
        ordering = ["echeance", "-pennylane_id"]
        verbose_name = "facture fournisseur Pennylane"
        verbose_name_plural = "factures fournisseurs Pennylane"

    def __str__(self):
        return f"{self.fournisseur} {self.numero or self.pennylane_id}"

    STATUTS = {
        "to_be_processed": ("À traiter", "neutre"), "to_be_paid": ("À payer", "info"),
        "partially_paid": ("Payée en partie", "attention"), "payment_error": ("Erreur de paiement", "alerte"),
        "payment_scheduled": ("Paiement programmé", "info"), "payment_in_progress": ("Paiement en cours", "info"),
        "payment_emitted": ("Paiement émis", "ok"), "payment_found": ("Paiement trouvé", "ok"),
        "paid_offline": ("Payée hors Pennylane", "ok"), "fully_paid": ("Payée", "ok"),
    }

    @property
    def statut_lisible(self):
        return self.STATUTS.get(self.statut_paiement, (self.statut_paiement or "—", "neutre"))[0]

    @property
    def statut_ton(self):
        if self.en_retard:
            return "alerte"
        return self.STATUTS.get(self.statut_paiement, ("", "neutre"))[1]

    @property
    def en_retard(self):
        from django.utils import timezone
        return bool(not self.payee and self.echeance and self.echeance < timezone.localdate())


class Mandat(models.Model):
    """Mandat de prélèvement d'un client : SEPA (Pennylane) ou GoCardless. L'IBAN n'est jamais copié en
    entier : seuls ses 4 derniers caractères sont gardés pour reconnaître le compte."""

    class Genre(models.TextChoices):
        SEPA = "sepa", "SEPA"
        GOCARDLESS = "gocardless", "GoCardless"

    genre = models.CharField(max_length=10, choices=Genre.choices)
    pennylane_id = models.PositiveBigIntegerField("identifiant Pennylane")
    client = models.ForeignKey(Client, on_delete=models.SET_NULL, null=True, blank=True,
                               related_name="mandats_pennylane")
    pennylane_client_id = models.PositiveBigIntegerField(null=True, blank=True)
    reference = models.CharField("référence (RUM)", max_length=100, blank=True)
    banque = models.CharField(max_length=100, blank=True)
    iban_fin = models.CharField("fin de l'IBAN", max_length=4, blank=True)
    signe_le = models.DateField("signé le", null=True, blank=True)
    statut = models.CharField(max_length=30, blank=True, help_text="Statut GoCardless ; vide pour SEPA.")
    lu_le = models.DateTimeField("lu le", auto_now=True)

    class Meta:
        ordering = ["-signe_le", "-pennylane_id"]
        constraints = [models.UniqueConstraint(fields=["genre", "pennylane_id"], name="pennylane_mandat_unique")]
        verbose_name = "mandat de prélèvement Pennylane"
        verbose_name_plural = "mandats de prélèvement Pennylane"

    ACTIFS_GOCARDLESS = ("active", "submitted", "pending_submission")
    STATUTS = {
        "pending_customer_approval": "En attente du client", "pending_submission": "En cours d'envoi",
        "submitted": "Envoyé à la banque", "active": "Actif", "failed": "Échec", "cancelled": "Annulé",
        "expired": "Expiré", "consumed": "Utilisé", "replaced": "Remplacé", "blocked": "Bloqué",
        "bank_disconnected": "Banque déconnectée",
    }

    def __str__(self):
        return f"Mandat {self.get_genre_display()} {self.reference or self.pennylane_id}"

    @property
    def actif(self):
        return self.genre == self.Genre.SEPA or self.statut in self.ACTIFS_GOCARDLESS

    @property
    def statut_lisible(self):
        if self.genre == self.Genre.SEPA:
            return "Signé"
        return self.STATUTS.get(self.statut, self.statut or "—")


class ExportFec(models.Model):
    """Fichier des écritures comptables (FEC) demandé à Pennylane pour le cabinet comptable.
    Le lien de téléchargement n'est valable que 30 minutes : redemandé à chaque clic, jamais enregistré."""
    pennylane_id = models.PositiveBigIntegerField("identifiant Pennylane", unique=True)
    debut = models.DateField("du")
    fin = models.DateField("au")
    statut = models.CharField(max_length=10, default="pending")
    demande_par = models.ForeignKey("auth.User", on_delete=models.SET_NULL, null=True, blank=True,
                                    related_name="+")
    demande_le = models.DateTimeField("demandé le", auto_now_add=True)

    class Meta:
        ordering = ["-demande_le"]
        verbose_name = "export FEC Pennylane"
        verbose_name_plural = "exports FEC Pennylane"

    def __str__(self):
        return f"FEC du {self.debut} au {self.fin}"

    STATUTS = {"pending": ("En préparation", "info"), "ready": ("Prêt", "ok"), "error": ("Erreur", "alerte")}

    @property
    def statut_lisible(self):
        return self.STATUTS.get(self.statut, (self.statut, "neutre"))[0]

    @property
    def statut_ton(self):
        return self.STATUTS.get(self.statut, ("", "neutre"))[1]
