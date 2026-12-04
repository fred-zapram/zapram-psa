"""Appareils Apple gérés dans Mosyle, rattachés aux clients du PSA.

Deux façons de relier un client à Mosyle (réglage « Lien Mosyle » de la fiche client) :
- compte Mosyle de la société, partagé : les appareils du client portent une étiquette (tag) Mosyle,
  par défaut son code client (CUAAMM-XXXX) ;
- compte Mosyle dédié au client : ses identifiants d'API sont lus dans son coffre 1Password
  (« <code> - <nom> », élément « Mosyle API »), jamais enregistrés par le PSA.
"""
from django.db import models
from django.utils import timezone

from clients.models import Client
from django.utils.translation import gettext_lazy as _


class LienMosyle(models.Model):
    class Mode(models.TextChoices):
        ETIQUETTE = "etiquette", _("Compte Mosyle de la société, appareils étiquetés")
        DEDIE = "dedie", _("Compte Mosyle dédié au client (identifiants dans 1Password)")

    client = models.OneToOneField(Client, on_delete=models.CASCADE, related_name="lien_mosyle")
    mode = models.CharField(max_length=10, choices=Mode.choices, default=Mode.ETIQUETTE)
    etiquette = models.CharField(
        _("étiquette Mosyle"), max_length=100, blank=True,
        help_text=_("Tag porté par les appareils du client dans Mosyle. Vide : le code client."))
    element_1password = models.CharField(
        _("élément 1Password"), max_length=100, default="Mosyle API", blank=True,
        help_text="Compte dédié : élément du coffre « <code> - <nom> » avec les champs "
                  "accessToken, username (e-mail administrateur) et password.")
    derniere_synchro = models.DateTimeField(_("dernière synchronisation"), null=True, blank=True)
    dernier_resultat = models.CharField(_("dernier résultat"), max_length=300, blank=True)
    en_erreur = models.BooleanField(default=False)

    class Meta:
        verbose_name = _("lien Mosyle")
        verbose_name_plural = _("liens Mosyle")

    def __str__(self):
        return (_("Mosyle · %(client)s") % {"client": self.client})

    @property
    def etiquette_effective(self):
        return (self.etiquette or self.client.code_client or "").strip()


class AppareilMosyle(models.Model):
    """Copie en lecture seule d'un appareil Mosyle, remplacée à chaque synchronisation."""
    client = models.ForeignKey(Client, on_delete=models.CASCADE, related_name="appareils_mosyle")
    udid = models.CharField("UDID", max_length=100)
    numero_serie = models.CharField(_("numéro de série"), max_length=50, blank=True)
    nom = models.CharField(max_length=200, blank=True)
    modele = models.CharField(_("modèle"), max_length=200, blank=True)
    systeme = models.CharField(_("système"), max_length=20, blank=True)
    version_systeme = models.CharField("version", max_length=30, blank=True)
    utilisateur = models.CharField(max_length=200, blank=True)
    utilisateur_email = models.EmailField(blank=True)
    numero_inventaire = models.CharField(_("numéro d'inventaire"), max_length=100, blank=True)
    etiquettes = models.CharField(max_length=500, blank=True)
    supervise = models.BooleanField(_("supervisé"), default=False)
    inscription = models.CharField(max_length=50, blank=True)
    disque_libre_go = models.DecimalField(max_digits=8, decimal_places=1, null=True, blank=True)
    disque_total_go = models.DecimalField(max_digits=8, decimal_places=1, null=True, blank=True)
    batterie = models.PositiveSmallIntegerField(null=True, blank=True)
    dernier_contact = models.DateTimeField(_("dernier contact"), null=True, blank=True)
    vu_le = models.DateTimeField(_("vu par la synchronisation"), default=timezone.now)

    class Meta:
        ordering = ["nom", "numero_serie"]
        constraints = [models.UniqueConstraint(fields=["client", "udid"], name="appareil_mosyle_unique")]
        verbose_name = _("appareil Mosyle")
        verbose_name_plural = _("appareils Mosyle")

    def __str__(self):
        return self.nom or self.numero_serie or self.udid

    @property
    def silencieux(self):
        """Pas de contact depuis plus de 30 jours (appareil éteint, perdu ou désinscrit)."""
        return bool(self.dernier_contact and (timezone.now() - self.dernier_contact).days > 30)

    @property
    def libelle_systeme(self):
        return {"mac": "macOS", "ios": "iOS", "ipados": "iPadOS", "tvos": "tvOS",
                "visionos": "visionOS"}.get(self.systeme.lower(), self.systeme)
