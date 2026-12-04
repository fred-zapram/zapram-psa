from django.conf import settings
from django.db import models
from django.utils.translation import gettext_lazy as _

from .catalogue import LANGUES


class PreferenceLangue(models.Model):
    """Langue de l'interface choisie par une personne. Sans ligne : la langue de l'installation."""
    user = models.OneToOneField(settings.AUTH_USER_MODEL, on_delete=models.CASCADE,
                                related_name="preference_langue")
    langue = models.CharField(_("langue"), max_length=10, choices=[(x.code, x.nom) for x in LANGUES])

    class Meta:
        verbose_name = _("langue préférée")
        verbose_name_plural = _("langues préférées")

    def __str__(self):
        return f"{self.user} : {self.langue}"
