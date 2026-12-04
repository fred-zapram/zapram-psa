"""Chrono de travail, rattaché à n'importe quel objet (ticket, tâche de projet…).

Un chrono par personne et par objet. Il cumule les secondes des périodes déjà
closes (``cumul_s``) ; ``reprise_le`` est l'heure de départ de la période en
cours, vide quand le chrono est en pause. À l'arrêt, l'app propriétaire de
l'objet crée sa saisie de temps (voir ``chrono.cibles``) et le chrono disparaît.
"""
import math

from django.conf import settings
from django.contrib.contenttypes.fields import GenericForeignKey
from django.contrib.contenttypes.models import ContentType
from django.db import models
from django.db.models import Q
from django.utils import timezone
from django.utils.translation import gettext_lazy as _


class Chrono(models.Model):
    utilisateur = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="chronos")
    content_type = models.ForeignKey(ContentType, on_delete=models.CASCADE)
    object_id = models.PositiveBigIntegerField()
    cible = GenericForeignKey("content_type", "object_id")
    demarre_le = models.DateTimeField(_("démarré le"), default=timezone.now)
    reprise_le = models.DateTimeField(_("en marche depuis"), null=True, blank=True,
                                      help_text=_("Vide quand le chrono est en pause."))
    cumul_s = models.PositiveIntegerField(_("secondes cumulées"), default=0,
                                          help_text=_("Temps des périodes déjà closes (avant la dernière pause)."))

    class Meta:
        ordering = ["-demarre_le"]
        verbose_name = "chrono"
        constraints = [
            models.UniqueConstraint(fields=["utilisateur", "content_type", "object_id"], name="chrono_unique"),
            models.UniqueConstraint(fields=["utilisateur"], condition=Q(reprise_le__isnull=False),
                                    name="chrono_un_seul_en_marche"),
        ]

    def __str__(self):
        return f"{self.utilisateur} · {self.content_type.model} {self.object_id} · {self.duree_texte()}"

    @property
    def en_marche(self):
        return self.reprise_le is not None

    def secondes(self, maintenant=None):
        en_cours = 0
        if self.reprise_le:
            en_cours = max(0, int(((maintenant or timezone.now()) - self.reprise_le).total_seconds()))
        return self.cumul_s + en_cours

    def minutes(self, maintenant=None):
        """Durée réelle à la minute la plus proche, une au moins."""
        return max(1, math.floor(self.secondes(maintenant) / 60 + 0.5))

    def duree_texte(self, maintenant=None):
        s = self.secondes(maintenant)
        h, reste = divmod(s, 3600)
        return f"{h}:{reste // 60:02d}:{reste % 60:02d}" if h else f"{reste // 60:02d}:{reste % 60:02d}"

    @property
    def cle_cible(self):
        return f"{self.content_type.app_label}.{self.content_type.model}:{self.object_id}"
