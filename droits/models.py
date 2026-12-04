from django.conf import settings
from django.db import models
from django.utils.translation import gettext_lazy as _


class GroupeAuthentik(models.Model):
    """Copie d'un groupe d'Authentik : nom, identifiant, membres connus du PSA.

    Les membres sont relus à chaque connexion (claim « groups ») et lors d'une synchronisation
    par l'API d'Authentik. Authentik reste la seule source : on n'ajoute personne ici.
    """
    nom = models.CharField("nom", max_length=150, unique=True)
    uuid = models.CharField(_("identifiant Authentik"), max_length=64, blank=True)
    present = models.BooleanField(_("présent dans Authentik"), null=True, default=None,
                                  help_text=_("Vide : pas encore vérifié par une synchronisation."))
    vu_le = models.DateTimeField(_("vu dans Authentik le"), null=True, blank=True)
    membres = models.ManyToManyField(settings.AUTH_USER_MODEL, blank=True, related_name="groupes_authentik")

    class Meta:
        ordering = ["nom"]
        verbose_name = _("groupe Authentik")
        verbose_name_plural = _("groupes Authentik")

    def __str__(self):
        return self.nom


class Module(models.Model):
    """Réglage d'accès d'un module (la définition elle-même est dans droits.modules)."""
    code = models.SlugField(unique=True)
    ordre = models.PositiveSmallIntegerField(default=0)
    tous = models.BooleanField(_("ouvert à tous les utilisateurs"), default=False)
    groupes = models.ManyToManyField(GroupeAuthentik, blank=True, related_name="modules")

    class Meta:
        ordering = ["ordre"]

    def __str__(self):
        return str(self.definition.nom) if self.definition else self.code

    @property
    def definition(self):
        from .modules import PAR_CODE
        return PAR_CODE.get(self.code)


class Synchronisation(models.Model):
    """Journal des synchronisations avec Authentik."""
    le = models.DateTimeField(auto_now_add=True)
    par = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL)
    reussie = models.BooleanField(default=True)
    resume = models.TextField(blank=True)

    class Meta:
        ordering = ["-le"]


class PreferenceMenu(models.Model):
    """Barre latérale propre à chaque personne : ordre des modules (glisser-déposer) et groupes repliés."""
    user = models.OneToOneField(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="preference_menu")
    ordre = models.JSONField(default=list)
    replis = models.JSONField(default=list, blank=True)

    class Meta:
        verbose_name = _("ordre du menu")
