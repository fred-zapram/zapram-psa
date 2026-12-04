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
from django.utils.translation import gettext as _, gettext_lazy

# Outils qui remontent des appareils (voir parc/sources.py).
SOURCES = {"mosyle": gettext_lazy("Mosyle"), "jamf": gettext_lazy("Jamf Pro"), "datto": gettext_lazy("Datto RMM"), "intune": gettext_lazy("Intune")}


class Appareil(models.Model):
    class Type(models.TextChoices):
        ORDINATEUR = "ordinateur", gettext_lazy("Ordinateur")
        MOBILE = "mobile", gettext_lazy("Téléphone")
        TABLETTE = "tablette", gettext_lazy("Tablette")
        SERVEUR = "serveur", gettext_lazy("Serveur")
        RESEAU = "reseau", gettext_lazy("Réseau")
        IMPRIMANTE = "imprimante", gettext_lazy("Imprimante")
        AUTRE = "autre", gettext_lazy("Autre")

    client = models.ForeignKey(Client, on_delete=models.CASCADE, related_name="parc")
    type = models.CharField(max_length=12, choices=Type.choices, default=Type.ORDINATEUR)
    nom = models.CharField(max_length=200, blank=True)
    modele = models.CharField(gettext_lazy("modèle"), max_length=200, blank=True)
    numero_serie = models.CharField(gettext_lazy("numéro de série"), max_length=100, blank=True)
    systeme = models.CharField(gettext_lazy("système"), max_length=100, blank=True)
    utilisateur = models.CharField(gettext_lazy("utilisateur (selon l'outil)"), max_length=200, blank=True)
    utilisateur_email = models.CharField(gettext_lazy("e-mail de l'utilisateur"), max_length=254, blank=True)
    contact = models.ForeignKey(Contact, on_delete=models.SET_NULL, null=True, blank=True,
                                related_name="appareils", help_text=gettext_lazy("Utilisateur principal de l'appareil."))
    contact_choisi = models.BooleanField(
        default=False, help_text=gettext_lazy("Contact choisi à la main : la synchronisation ne le change plus."))
    saisi_a_la_main = models.BooleanField(default=False)
    notes = models.CharField(max_length=300, blank=True)
    dernier_contact = models.DateTimeField(gettext_lazy("dernier contact"), null=True, blank=True)
    retire_le = models.DateTimeField(
        gettext_lazy("retiré le"), null=True, blank=True,
        help_text=gettext_lazy("Plus remonté par aucun outil : ne compte plus dans les contrats."))
    contrat = models.ForeignKey(Contrat, on_delete=models.SET_NULL, null=True, blank=True,
                                related_name="appareils_couverts")
    exclu = models.BooleanField(
        gettext_lazy("hors contrat"), default=False,
        help_text=gettext_lazy("Jamais rattaché automatiquement à un contrat (appareil personnel, en prêt…)."))
    cree_le = models.DateTimeField(auto_now_add=True)
    modifie_le = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["type", "nom", "numero_serie"]
        constraints = [models.UniqueConstraint(
            fields=["client", "numero_serie"], condition=~Q(numero_serie=""), name="parc_appareil_serie_unique")]
        verbose_name = "appareil"
        verbose_name_plural = "appareils"

    def __str__(self):
        return self.nom or self.numero_serie or (_("Appareil %(pk)s") % {"pk": self.pk})

    def clean(self):
        if self.contrat_id and self.contrat.client_id != self.client_id:
            raise ValidationError({"contrat": _("Ce contrat est celui d'un autre client.")})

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
    id_source = models.CharField(gettext_lazy("identifiant dans l'outil"), max_length=200)
    vu_le = models.DateTimeField(default=timezone.now)

    class Meta:
        constraints = [models.UniqueConstraint(fields=["source", "id_source"], name="parc_source_unique")]
        verbose_name = gettext_lazy("source d'un appareil")
        verbose_name_plural = gettext_lazy("sources des appareils")

    def __str__(self):
        return f"{SOURCES.get(self.source, self.source)} {self.id_source}"


class Perimetre(models.Model):
    """Fait d'un contrat un contrat MSP (infogérance) : il couvre des appareils, des utilisateurs, des services.

    Un contrat sans périmètre (régie, forfait d'heures…) ne reçoit jamais d'appareil automatiquement.
    """
    contrat = models.OneToOneField(Contrat, on_delete=models.CASCADE, related_name="perimetre")
    auto_appareils = models.BooleanField(
        gettext_lazy("rattacher automatiquement les nouveaux appareils"), default=True,
        help_text=gettext_lazy("Tout appareil du client remonté par un outil entre dans ce contrat, sauf s'il est marqué hors contrat."))
    auto_utilisateurs = models.BooleanField(
        gettext_lazy("compter automatiquement les utilisateurs des appareils couverts"), default=True)

    class Meta:
        verbose_name = gettext_lazy("périmètre de contrat")
        verbose_name_plural = gettext_lazy("périmètres de contrat")

    def __str__(self):
        return (_("Périmètre · %(contrat)s") % {"contrat": self.contrat})


def perimetre_de(contrat):
    """Le périmètre du contrat, ou None si ce n'est pas un contrat MSP."""
    try:
        return contrat.perimetre
    except Perimetre.DoesNotExist:
        return None


class UtilisateurCouvert(models.Model):
    class Origine(models.TextChoices):
        AUTO = "auto", gettext_lazy("Utilisateur d'un appareil couvert")
        MANUEL = "manuel", gettext_lazy("Ajouté à la main")

    contrat = models.ForeignKey(Contrat, on_delete=models.CASCADE, related_name="utilisateurs_couverts")
    contact = models.ForeignKey(Contact, on_delete=models.CASCADE, related_name="contrats_couverts")
    origine = models.CharField(max_length=10, choices=Origine.choices, default=Origine.MANUEL)
    exclu = models.BooleanField(
        default=False, help_text=gettext_lazy("Retiré à la main : n'est plus ajouté automatiquement."))
    ajoute_le = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["contact__nom", "contact__prenom"]
        constraints = [models.UniqueConstraint(fields=["contrat", "contact"], name="parc_utilisateur_unique")]
        verbose_name = gettext_lazy("utilisateur couvert")
        verbose_name_plural = gettext_lazy("utilisateurs couverts")

    def __str__(self):
        return f"{self.contact} · {self.contrat}"


class ServiceCouvert(models.Model):
    contrat = models.ForeignKey(Contrat, on_delete=models.CASCADE, related_name="services_couverts")
    libelle = models.CharField("service", max_length=200,
                               help_text=gettext_lazy("Exemple : Microsoft 365 Business Premium, sauvegarde, boîte mail."))
    quantite = models.PositiveIntegerField(gettext_lazy("quantité"), default=1)
    notes = models.CharField(max_length=300, blank=True)
    ajoute_le = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["libelle"]
        verbose_name = gettext_lazy("service couvert")
        verbose_name_plural = gettext_lazy("services couverts")

    def __str__(self):
        return f"{self.libelle} × {self.quantite}"
