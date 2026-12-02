"""Parc des clients et périmètre des contrats (MSP, infogérance).

- `Appareil` : un appareil du client, une seule fois même s'il remonte de plusieurs outils
  (Mosyle, Jamf, Datto RMM, Intune), reconnu par son numéro de série. Peut aussi être saisi à la main.
- `SourceAppareil` : d'où vient l'appareil (outil + identifiant dans l'outil).
- `Perimetre` : réglages d'un contrat (rattachement automatique des nouveaux appareils et utilisateurs).
- `UtilisateurCouvert` et `ServiceCouvert` : ce que couvre le contrat en plus des appareils.

Les compteurs (utilisateurs, appareils par type, services) serviront aux offres MSP.
"""
from django.core.exceptions import ValidationError
from django.db import models
from django.db.models import Q
from django.utils import timezone

from clients.models import Client, Contact, Contrat

# Outils qui remontent des appareils (voir parc/sources.py).
SOURCES = {"mosyle": "Mosyle", "jamf": "Jamf Pro", "datto": "Datto RMM", "intune": "Intune"}


class Appareil(models.Model):
    class Type(models.TextChoices):
        ORDINATEUR = "ordinateur", "Ordinateur"
        MOBILE = "mobile", "Téléphone"
        TABLETTE = "tablette", "Tablette"
        SERVEUR = "serveur", "Serveur"
        RESEAU = "reseau", "Réseau"
        IMPRIMANTE = "imprimante", "Imprimante"
        AUTRE = "autre", "Autre"

    client = models.ForeignKey(Client, on_delete=models.CASCADE, related_name="parc")
    type = models.CharField(max_length=12, choices=Type.choices, default=Type.ORDINATEUR)
    nom = models.CharField(max_length=200, blank=True)
    modele = models.CharField("modèle", max_length=200, blank=True)
    numero_serie = models.CharField("numéro de série", max_length=100, blank=True)
    systeme = models.CharField("système", max_length=100, blank=True)
    utilisateur = models.CharField("utilisateur (selon l'outil)", max_length=200, blank=True)
    utilisateur_email = models.CharField("e-mail de l'utilisateur", max_length=254, blank=True)
    contact = models.ForeignKey(Contact, on_delete=models.SET_NULL, null=True, blank=True,
                                related_name="appareils", help_text="Utilisateur principal de l'appareil.")
    contact_choisi = models.BooleanField(
        default=False, help_text="Contact choisi à la main : la synchronisation ne le change plus.")
    saisi_a_la_main = models.BooleanField(default=False)
    notes = models.CharField(max_length=300, blank=True)
    dernier_contact = models.DateTimeField("dernier contact", null=True, blank=True)
    retire_le = models.DateTimeField(
        "retiré le", null=True, blank=True,
        help_text="Plus remonté par aucun outil : ne compte plus dans les contrats.")
    contrat = models.ForeignKey(Contrat, on_delete=models.SET_NULL, null=True, blank=True,
                                related_name="appareils_couverts")
    exclu = models.BooleanField(
        "hors contrat", default=False,
        help_text="Jamais rattaché automatiquement à un contrat (appareil personnel, en prêt…).")
    cree_le = models.DateTimeField(auto_now_add=True)
    modifie_le = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["type", "nom", "numero_serie"]
        constraints = [models.UniqueConstraint(
            fields=["client", "numero_serie"], condition=~Q(numero_serie=""), name="parc_appareil_serie_unique")]
        verbose_name = "appareil"
        verbose_name_plural = "appareils"

    def __str__(self):
        return self.nom or self.numero_serie or f"Appareil {self.pk}"

    def clean(self):
        if self.contrat_id and self.contrat.client_id != self.client_id:
            raise ValidationError({"contrat": "Ce contrat est celui d'un autre client."})

    @property
    def actif(self):
        return self.retire_le is None

    @property
    def silencieux(self):
        return bool(self.dernier_contact and (timezone.now() - self.dernier_contact).days > 30)

    @property
    def libelles_sources(self):
        return [SOURCES.get(s.source, s.source) for s in self.sources.all()]


class SourceAppareil(models.Model):
    appareil = models.ForeignKey(Appareil, on_delete=models.CASCADE, related_name="sources")
    source = models.CharField(max_length=20)
    id_source = models.CharField("identifiant dans l'outil", max_length=200)
    vu_le = models.DateTimeField(default=timezone.now)

    class Meta:
        constraints = [models.UniqueConstraint(fields=["source", "id_source"], name="parc_source_unique")]
        verbose_name = "source d'un appareil"
        verbose_name_plural = "sources des appareils"

    def __str__(self):
        return f"{SOURCES.get(self.source, self.source)} {self.id_source}"


class Perimetre(models.Model):
    """Fait d'un contrat un contrat MSP (infogérance) : il couvre des appareils, des utilisateurs, des services.

    Un contrat sans périmètre (régie, forfait d'heures…) ne reçoit jamais d'appareil automatiquement.
    """
    contrat = models.OneToOneField(Contrat, on_delete=models.CASCADE, related_name="perimetre")
    auto_appareils = models.BooleanField(
        "rattacher automatiquement les nouveaux appareils", default=True,
        help_text="Tout appareil du client remonté par un outil entre dans ce contrat, sauf s'il est marqué hors contrat.")
    auto_utilisateurs = models.BooleanField(
        "compter automatiquement les utilisateurs des appareils couverts", default=True)

    class Meta:
        verbose_name = "périmètre de contrat"
        verbose_name_plural = "périmètres de contrat"

    def __str__(self):
        return f"Périmètre · {self.contrat}"


def perimetre_de(contrat):
    """Le périmètre du contrat, ou None si ce n'est pas un contrat MSP."""
    try:
        return contrat.perimetre
    except Perimetre.DoesNotExist:
        return None


class UtilisateurCouvert(models.Model):
    class Origine(models.TextChoices):
        AUTO = "auto", "Utilisateur d'un appareil couvert"
        MANUEL = "manuel", "Ajouté à la main"

    contrat = models.ForeignKey(Contrat, on_delete=models.CASCADE, related_name="utilisateurs_couverts")
    contact = models.ForeignKey(Contact, on_delete=models.CASCADE, related_name="contrats_couverts")
    origine = models.CharField(max_length=10, choices=Origine.choices, default=Origine.MANUEL)
    exclu = models.BooleanField(
        default=False, help_text="Retiré à la main : n'est plus ajouté automatiquement.")
    ajoute_le = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["contact__nom", "contact__prenom"]
        constraints = [models.UniqueConstraint(fields=["contrat", "contact"], name="parc_utilisateur_unique")]
        verbose_name = "utilisateur couvert"
        verbose_name_plural = "utilisateurs couverts"

    def __str__(self):
        return f"{self.contact} · {self.contrat}"


class ServiceCouvert(models.Model):
    contrat = models.ForeignKey(Contrat, on_delete=models.CASCADE, related_name="services_couverts")
    libelle = models.CharField("service", max_length=200,
                               help_text="Exemple : Microsoft 365 Business Premium, sauvegarde, boîte mail.")
    quantite = models.PositiveIntegerField("quantité", default=1)
    notes = models.CharField(max_length=300, blank=True)
    ajoute_le = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["libelle"]
        verbose_name = "service couvert"
        verbose_name_plural = "services couverts"

    def __str__(self):
        return f"{self.libelle} × {self.quantite}"
