"""Annexes d'un devis : pièces jointes et proposition commerciale.

Les fichiers sont rangés dans le dossier Nextcloud du client, à côté des projets :
<dossier du client>/Projets/<numéro du devis>/<fichier>. Ils partent avec le devis
quand on l'envoie en signature (seulement ceux cochés « joindre », et seulement les PDF).

La proposition commerciale est le document explicatif, facultatif : SI existant du client,
teneur du projet, résumé des coûts repris du devis. Elle est rédigée à l'écran puis
compilée en PDF avec la classe LaTeX zapram.cls (voir latex.py).
"""
import posixpath

from django.conf import settings
from django.db import models
from django.utils.text import get_valid_filename

from commercial.models import Proposition
from support.stockage import stockage_pieces_jointes
from django.utils.translation import gettext_lazy as _

TAILLE_MAX = 25 * 1024 * 1024
TYPES_IMAGE = ("image/png", "image/jpeg")


def dossier_devis(devis):
    client = devis.opportunite.client
    base = (client.dossier_nextcloud or f"{settings.NEXTCLOUD_RACINE_CLIENTS}/_A QUALIFIER").rstrip("/")
    return f"{base}/Projets/{devis.numero}"


def chemin_piece(instance, nom_fichier):
    return f"{dossier_devis(instance.devis)}/{get_valid_filename(nom_fichier)}"


class PieceJointeDevis(models.Model):
    class Origine(models.TextChoices):
        FICHIER = "fichier", _("Document")
        UNIFI = "unifi", _("UniFi Design Center")
        PROPOSITION = "proposition", _("Proposition commerciale")

    devis = models.ForeignKey(Proposition, on_delete=models.CASCADE, related_name="pieces_jointes")
    origine = models.CharField(max_length=12, choices=Origine.choices, default=Origine.FICHIER)
    fichier = models.FileField(upload_to=chemin_piece, storage=stockage_pieces_jointes, max_length=500,
                               blank=True)
    lien = models.URLField(_("lien de partage"), max_length=500, blank=True,
                           help_text=_("Projet UniFi Design Center (design.ui.com), par exemple."))
    nom = models.CharField(max_length=255)
    taille = models.PositiveIntegerField(default=0)
    type_mime = models.CharField(max_length=100, blank=True)
    joindre_signature = models.BooleanField(
        _("joindre à la signature"), default=True,
        help_text=_("Envoyée au client avec le devis (PDF seulement)."))
    dans_proposition = models.BooleanField(
        _("insérer dans la proposition commerciale"), default=False,
        help_text=_("Image (PNG, JPEG) reprise en figure dans la proposition commerciale."))
    ordre = models.PositiveSmallIntegerField(default=0)
    ajoutee_par = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True,
                                    blank=True, related_name="+")
    ajoutee_le = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["ordre", "id"]
        verbose_name = _("pièce jointe du devis")
        verbose_name_plural = _("pièces jointes des devis")

    def __str__(self):
        return self.nom

    @property
    def est_pdf(self):
        return self.type_mime == "application/pdf" or self.nom.lower().endswith(".pdf")

    @property
    def est_image(self):
        return self.type_mime in TYPES_IMAGE

    @property
    def extension(self):
        return posixpath.splitext(self.nom)[1].lstrip(".").upper()

    def supprimer(self):
        """Retire la pièce ; le fichier n'est effacé que si aucune autre version du devis ne s'en sert."""
        nom = self.fichier.name
        self.delete()
        if nom and not PieceJointeDevis.objects.filter(fichier=nom).exists():
            try:
                self.fichier.storage.delete(nom)
            except Exception:  # noqa: BLE001 (un fichier déjà absent ne bloque pas)
                pass


class PropositionCommerciale(models.Model):
    class TLP(models.TextChoices):
        CLEAR = "clear", "TLP:CLEAR"
        GREEN = "green", "TLP:GREEN"
        AMBER = "amber", "TLP:AMBER"
        AMBERSTRICT = "amberstrict", "TLP:AMBER+STRICT"

    devis = models.OneToOneField(Proposition, on_delete=models.CASCADE,
                                 related_name="proposition_commerciale")
    titre = models.CharField(max_length=150, help_text=_("Titre de la page de garde, ex. « Gestion moderne de parc »."))
    tlp = models.CharField(_("confidentialité"), max_length=12, choices=TLP.choices, default=TLP.GREEN)
    contexte = models.TextField(
        "situation", blank=True,
        help_text=_("Le client en quelques lignes (activité, effectif, lieu) et ce qui l'amène."))
    si_existant = models.TextField(_("système d'information existant"), blank=True)
    besoins = models.TextField(_("besoins exprimés"), blank=True)
    solution = models.TextField("proposition", blank=True, help_text=_("La solution préconisée, par thème (## Titre)."))
    mise_en_oeuvre = models.TextField(_("mise en œuvre"), blank=True)
    inclure_couts = models.BooleanField(_("résumé des coûts repris du devis"), default=True)
    support = models.TextField(_("contrat de support"), blank=True, help_text=_("Laisser vide pour ne pas en parler."))
    joindre_signature = models.BooleanField(
        _("joindre à la signature"), default=True, help_text=_("Le PDF part avec le devis, en première annexe."))
    pdf = models.OneToOneField(PieceJointeDevis, on_delete=models.SET_NULL, null=True, blank=True,
                               related_name="+", editable=False)
    finale = models.BooleanField(default=False, editable=False)
    generee_le = models.DateTimeField(null=True, blank=True, editable=False)
    modifiee_le = models.DateTimeField(auto_now=True)

    class Meta:
        verbose_name = _("proposition commerciale")

    def __str__(self):
        return f"{self.titre} ({self.devis.numero})"

    SECTIONS = ("contexte", "si_existant", "besoins", "solution", "mise_en_oeuvre")

    @property
    def a_jour(self):
        """Le PDF reflète-t-il le texte actuel ?"""
        return bool(self.pdf_id and self.generee_le and self.generee_le >= self.modifiee_le)

    def avancement(self):
        from documentation.rendu import etat
        etats = [etat(getattr(self, s)) for s in self.SECTIONS]
        return {"vides": etats.count("vide"), "a_completer": etats.count("a_completer")}
