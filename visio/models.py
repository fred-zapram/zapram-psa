"""Visios lancées depuis un ticket ou un rendez-vous (Nextcloud Talk, Zoom).

Le PSA ne garde que le lien d'invitation : la réunion vit dans l'outil de visio.
"""
from django.conf import settings
from django.db import models
from django.utils.translation import gettext_lazy as _

OUTILS = (("talk", _("Nextcloud Talk")), ("zoom", _("Zoom")))


class Visio(models.Model):
    outil = models.CharField(max_length=20, choices=OUTILS)
    identifiant = models.CharField(_("identifiant chez l'outil"), max_length=100, blank=True)
    lien = models.URLField(_("lien d'invitation"), max_length=500)
    sujet = models.CharField(max_length=255, blank=True)
    ticket = models.ForeignKey("support.Ticket", on_delete=models.CASCADE, null=True, blank=True,
                               related_name="visios")
    rendez_vous = models.ForeignKey("commandes.RendezVous", on_delete=models.CASCADE, null=True, blank=True,
                                    related_name="visios")
    envoyee_au_client = models.BooleanField(default=False)
    cree_par = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True,
                                 related_name="+")
    cree_le = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-cree_le"]
        verbose_name = "visio"

    def __str__(self):
        return f"{self.get_outil_display()} · {self.sujet}"
