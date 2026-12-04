"""Devis et factures envoyés au client par e-mail, depuis la boîte commerciale (ENVOIS_EMAIL).

Chaque essai laisse une trace, réussi ou non : destinataires, objet, texte, pièces jointes. Le PDF lui-même
n'est pas gardé (le devis se régénère, la facture est chez Pennylane).
"""
from django.conf import settings
from django.db import models

from clients.models import Client
from django.utils.translation import gettext_lazy as _


class Envoi(models.Model):
    class Genre(models.TextChoices):
        DEVIS = "devis", _("Devis")
        FACTURE = "facture", _("Facture")

    class Statut(models.TextChoices):
        ENVOYE = "envoye", _("Envoyé")
        ECHEC = "echec", _("Échec")

    genre = models.CharField(max_length=8, choices=Genre.choices)
    client = models.ForeignKey(Client, on_delete=models.CASCADE, related_name="envois")
    proposition = models.ForeignKey("commercial.Proposition", on_delete=models.CASCADE, null=True, blank=True,
                                    related_name="envois", verbose_name="devis")
    facture = models.ForeignKey("facturation.Facture", on_delete=models.CASCADE, null=True, blank=True,
                                related_name="envois")
    expediteur = models.CharField("de", max_length=250)
    destinataires = models.TextField(_("à"), help_text=_("Adresses séparées par des virgules."))
    copie = models.TextField("copie", blank=True)
    objet = models.CharField(max_length=250)
    corps = models.TextField("message")
    pieces = models.JSONField(_("pièces jointes"), default=list, blank=True,
                              help_text="[{nom, octets}] : noms et tailles seulement.")
    statut = models.CharField(max_length=8, choices=Statut.choices, default=Statut.ENVOYE)
    erreur = models.TextField(blank=True)
    message_id = models.CharField(max_length=250, blank=True)
    copie_envoyes = models.BooleanField(_("rangé dans « Envoyés »"), default=False)
    par = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True,
                            related_name="+")
    cree_le = models.DateTimeField("le", auto_now_add=True)

    class Meta:
        ordering = ["-cree_le", "-pk"]
        verbose_name = _("envoi par e-mail")
        verbose_name_plural = _("envois par e-mail")

    def __str__(self):
        return f"{self.objet} → {self.destinataires}"

    @property
    def reussi(self):
        return self.statut == self.Statut.ENVOYE
