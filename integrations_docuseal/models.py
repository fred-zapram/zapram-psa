"""Suivi de la signature électronique d'un devis dans Sign (Docuseal).

Une ligne par devis (commercial.Proposition) envoyé en signature. Les autres modules la lisent par
``getattr(proposition, "signature", None)`` sans dépendre de cette app.
"""
import secrets

from django.conf import settings
from django.db import models
from django.utils.translation import gettext_lazy as _


def _jeton():
    return secrets.token_urlsafe(24)


class Signature(models.Model):
    class Statut(models.TextChoices):
        A_IMPORTER = "a_importer", _("À importer dans Sign")
        PRETE = "prete", _("Prête à envoyer")
        ENVOYEE = "envoyee", _("Envoyée au client")
        OUVERTE = "ouverte", _("Ouverte par le client")
        SIGNEE = "signee", _("Signée")
        REFUSEE = "refusee", _("Refusée")
        EXPIREE = "expiree", _("Expirée")
        ANNULEE = "annulee", _("Annulée")

    EN_COURS = (Statut.A_IMPORTER, Statut.PRETE, Statut.ENVOYEE, Statut.OUVERTE)

    proposition = models.OneToOneField("commercial.Proposition", on_delete=models.CASCADE,
                                       related_name="signature", verbose_name="devis")
    statut = models.CharField(max_length=12, choices=Statut.choices, default=Statut.A_IMPORTER)
    nom_document = models.CharField(_("nom dans Sign"), max_length=200)
    jeton = models.CharField(max_length=64, default=_jeton, editable=False,
                             help_text=_("Clé de l'adresse temporaire du PDF, lue par Sign à l'import."))
    empreinte = models.CharField(max_length=64, blank=True, editable=False,
                                 help_text=_("Empreinte du devis au moment de la préparation."))
    annexes = models.JSONField(_("annexes jointes"), default=list, blank=True)
    modele_id = models.PositiveIntegerField(_("modèle Sign"), null=True, blank=True)
    soumission_id = models.PositiveIntegerField(_("demande Sign"), null=True, blank=True, db_index=True)
    signataire_nom = models.CharField("signataire", max_length=200, blank=True)
    signataire_email = models.EmailField(_("e-mail du signataire"), blank=True)
    preparee_le = models.DateTimeField(_("préparée le"), auto_now_add=True)
    envoyee_le = models.DateTimeField(_("envoyée le"), null=True, blank=True)
    ouverte_le = models.DateTimeField(_("ouverte le"), null=True, blank=True)
    signee_le = models.DateTimeField(_("signée le"), null=True, blank=True)
    refusee_le = models.DateTimeField(_("refusée le"), null=True, blank=True)
    motif_refus = models.TextField(_("motif du refus"), blank=True)
    chemin_nextcloud = models.CharField(_("PDF signé"), max_length=500, blank=True,
                                        help_text=_("Chemin du PDF signé dans le dossier Nextcloud du client."))
    chemin_audit = models.CharField(_("piste d'audit"), max_length=500, blank=True)
    erreur = models.TextField(_("dernière erreur"), blank=True)
    par = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL,
                            related_name="+", verbose_name=_("envoyée par"))
    modifiee_le = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["-preparee_le"]
        verbose_name = _("signature de devis")
        verbose_name_plural = _("signatures de devis")

    def __str__(self):
        return f"{self.nom_document} ({self.get_statut_display()})"

    TONS = {"a_importer": "attention", "prete": "attention", "envoyee": "info", "ouverte": "info",
            "signee": "ok", "refusee": "alerte", "expiree": "neutre", "annulee": "neutre"}

    @property
    def ton(self):
        return self.TONS.get(self.statut, "neutre")

    @property
    def en_cours(self):
        return self.statut in self.EN_COURS

    @property
    def nom_fichier(self):
        return f"{self.nom_document}.pdf"

    def nouveau_jeton(self):
        self.jeton = _jeton()
