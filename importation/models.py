"""Imports CSV (Réglages > Importation) : le fichier lu, son mappage, son rapport."""
from django.conf import settings
from django.db import models
from django.utils.translation import gettext_lazy as _


class Importation(models.Model):
    class Type(models.TextChoices):
        CLIENTS = "clients", _("Clients")
        ARTICLES = "articles", _("Articles")

    class Doublons(models.TextChoices):
        IGNORER = "ignorer", _("Ignorer la ligne")
        COMPLETER = "completer", _("Compléter les champs vides de la fiche existante")
        METTRE_A_JOUR = "maj", _("Mettre à jour la fiche existante")

    class Etat(models.TextChoices):
        MAPPAGE = "mappage", _("Mappage à faire")
        APERCU = "apercu", _("Prêt à importer")
        TERMINEE = "terminee", _("Importé")

    type = models.CharField(max_length=10, choices=Type.choices)
    nom_fichier = models.CharField("fichier", max_length=200)
    separateur = models.CharField(_("séparateur"), max_length=2, default=";")
    encodage = models.CharField(max_length=20, default="utf-8")
    entetes = models.JSONField(default=list)
    lignes = models.JSONField(default=list)
    correspondances = models.JSONField(default=dict, blank=True,
                                       help_text="{indice de colonne : code du champ}")
    doublons = models.CharField(_("en cas de doublon"), max_length=10, choices=Doublons.choices,
                                default=Doublons.IGNORER)
    valeur_defaut = models.CharField(
        _("valeur par défaut"), max_length=20, blank=True,
        help_text=_("Statut d'un client ou type d'un article quand la colonne est absente ou vide."))
    etat = models.CharField(max_length=10, choices=Etat.choices, default=Etat.MAPPAGE)
    rapport = models.JSONField(default=dict, blank=True)
    cree_par = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True,
                                 related_name="+")
    cree_le = models.DateTimeField(_("créé le"), auto_now_add=True)
    terminee_le = models.DateTimeField(_("importé le"), null=True, blank=True)

    class Meta:
        ordering = ["-cree_le"]
        verbose_name = "importation"

    def __str__(self):
        return f"{self.get_type_display()} · {self.nom_fichier} ({self.cree_le:%d/%m/%Y %H:%M})"

    @property
    def nb_lignes(self):
        return len(self.lignes)


class Correspondance(models.Model):
    """Mappage mémorisé : tel en-tête de colonne va dans tel champ (vide = colonne ignorée)."""
    type = models.CharField(max_length=10, choices=Importation.Type.choices)
    entete = models.CharField(_("en-tête (normalisé)"), max_length=200)
    champ = models.CharField(max_length=40, blank=True)
    modifie_le = models.DateTimeField(auto_now=True)

    class Meta:
        constraints = [models.UniqueConstraint(fields=["type", "entete"], name="correspondance_unique")]
        ordering = ["type", "entete"]

    def __str__(self):
        return f"{self.type} : {self.entete} → {self.champ or '(ignorée)'}"


class ObjetRepris(models.Model):
    """Trace d'une reprise depuis un autre logiciel (Dolibarr) : tel objet de l'ancien outil est
    devenu tel objet du PSA. Relancer la reprise retrouve ainsi ses fiches au lieu de les doubler."""
    source = models.CharField(max_length=20)
    type = models.CharField(max_length=20, help_text="tiers, contact, contrat, produit")
    id_externe = models.CharField("identifiant dans l'ancien outil", max_length=50)
    objet_id = models.PositiveBigIntegerField("identifiant dans le PSA")
    repris_le = models.DateTimeField("repris le", auto_now=True)

    class Meta:
        constraints = [models.UniqueConstraint(fields=["source", "type", "id_externe"], name="objet_repris_unique")]
        verbose_name = "objet repris"
        verbose_name_plural = "objets repris"

    def __str__(self):
        return f"{self.source} {self.type} {self.id_externe} → {self.objet_id}"
