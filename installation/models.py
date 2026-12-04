from django.conf import settings
from django.db import models

from langues.catalogue import LANGUES
from langues.devises import DEVISES
from django.utils.translation import gettext_lazy as _


class Installation(models.Model):
    """Choix faits dans l'assistant d'installation : une seule ligne (pk=1).

    Les valeurs vides laissent la main à l'environnement (PSA_SOCIETE_NOM, PSA_THEME…). Aucun secret ici.
    """
    ETATS = [("fait", _("Fait")), ("passe", _("Passé"))]

    societe_nom = models.CharField(_("nom de la société"), max_length=120, blank=True)
    sigle = models.CharField("sigle", max_length=20, blank=True,
                             help_text=_("Affiché en haut du menu. Vide : le nom en majuscules."))
    langue = models.CharField(
        _("langue"), max_length=10, blank=True, choices=[(x.code, x.nom) for x in LANGUES],
        help_text=_("Langue de l'interface pour qui n'en a pas choisi, et des documents envoyés aux clients. "
                  "Vide : PSA_LANGUE, sinon le français."))
    devise = models.CharField(
        _("devise principale"), max_length=3, blank=True, choices=[(d.code, d.code) for d in DEVISES],
        help_text=_("Prix de vente, devis, factures et tableaux de bord. Vide : PSA_DEVISE, sinon l'euro."))
    couleurs = models.JSONField("couleurs", default=dict, blank=True)
    technos = models.JSONField("technologies", default=dict, blank=True)  # question -> code du choix
    options = models.JSONField("options", default=list, blank=True)  # codes de PSA_OPTIONS
    etapes = models.JSONField(_("étapes"), default=dict, blank=True)  # étape -> "fait" | "passe"
    termine_le = models.DateTimeField(_("assistant terminé le"), null=True, blank=True)
    modifie_le = models.DateTimeField(auto_now=True)
    modifie_par = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL,
                                    related_name="+")

    class Meta:
        verbose_name = "installation"
        verbose_name_plural = "installation"

    def __str__(self):
        return self.societe_nom or "Installation"

    @classmethod
    def courante(cls):
        """La ligne de l'installation, ou None tant que l'assistant n'a jamais été ouvert."""
        return cls.objects.filter(pk=1).first()

    @classmethod
    def obtenir(cls):
        return cls.objects.get_or_create(pk=1)[0]


class Logo(models.Model):
    """Fichier de la charte importé dans l'assistant, rangé en base pour être servi sans réglage du
    serveur web (y compris sur la page de connexion et le portail)."""
    CLES = [("logo", _("Logo")), ("logo_blanc", _("Logo blanc (fonds sombres)")),
            ("symbole_blanc", _("Symbole blanc (menu)")), ("icone", _("Icône (onglet, écran d'accueil)"))]

    cle = models.CharField(max_length=20, choices=CLES, unique=True)
    nom_fichier = models.CharField(max_length=200, blank=True)
    type_mime = models.CharField(max_length=50)
    contenu = models.BinaryField()
    empreinte = models.CharField(max_length=16)
    modifie_le = models.DateTimeField(auto_now=True)

    class Meta:
        verbose_name = "logo"

    def __str__(self):
        return self.get_cle_display()

    @property
    def extension(self):
        return {"image/svg+xml": "svg", "image/png": "png", "image/jpeg": "jpg", "image/webp": "webp"}.get(
            self.type_mime, "bin")
