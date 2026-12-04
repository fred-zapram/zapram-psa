"""Postes joignables par un logiciel de prise en main (RustDesk, TeamViewer, AnyDesk), rattachés à un client
et, si on le sait, à la personne qui s'en sert.

Aucun mot de passe ici : la personne donne son code à usage unique au moment de la prise en main,
ou le mot de passe permanent est rangé dans 1Password (coffre « Client <code> »).
"""
import re

from django.conf import settings
from django.core.exceptions import ValidationError
from django.db import models
from django.utils.translation import gettext as _, gettext_lazy

OUTILS = (("rustdesk", gettext_lazy("RustDesk")), ("teamviewer", gettext_lazy("TeamViewer")), ("anydesk", gettext_lazy("AnyDesk")))
NOMS_OUTILS = dict(OUTILS)

# ID numérique (9 ou 10 chiffres d'ordinaire), ID personnalisé RustDesk (lettres, chiffres, _ et -)
# ou alias AnyDesk (nom@ad).
MOTIFS_ID = {
    "rustdesk": re.compile(r"[A-Za-z0-9_-]{6,32}"),
    "teamviewer": re.compile(r"\d{6,12}"),
    "anydesk": re.compile(r"\d{6,12}|[a-z0-9_.-]{2,40}@[a-z0-9_.-]{2,40}"),
}


def normaliser_id(valeur, outil="rustdesk", chiffres_seuls=False):
    """« 123 456 789 » → « 123456789 ». Lève ValidationError si ce n'est pas un ID de cet outil.

    chiffres_seuls : pour le portail, où un client pourrait taper son mot de passe à la place de l'ID.
    """
    brut = re.sub(r"[\s.]", "", valeur or "") if "@" not in (valeur or "") else (valeur or "").strip().lower()
    motif = MOTIFS_ID.get(outil, MOTIFS_ID["rustdesk"])
    if not motif.fullmatch(brut) or (chiffres_seuls and not re.fullmatch(r"\d{6,12}", brut)):
        raise ValidationError((_("Ce n'est pas un ID %(get)s : 9 ou 10 chiffres en général, affichés sous « ID » dans la fenêtre du logiciel.") % {"get": NOMS_OUTILS.get(outil, outil)}))
    return brut


def id_lisible(valeur):
    """Chiffres groupés par trois, comme les logiciels les affichent."""
    if valeur and valeur.isdigit():
        return " ".join(valeur[max(i - 3, 0):i] for i in range(len(valeur), 0, -3)[::-1])
    return valeur


class Poste(models.Model):
    class Source(models.TextChoices):
        EQUIPE = "equipe", gettext_lazy("Saisi par l'équipe")
        PORTAIL = "portail", gettext_lazy("Donné sur le portail")
        SANS_COMPTE = "sans_compte", gettext_lazy("Donné sans connexion")

    outil = models.CharField("logiciel", max_length=20, choices=OUTILS, default="rustdesk")
    identifiant = models.CharField("ID", max_length=64)
    nom = models.CharField(gettext_lazy("nom du poste"), max_length=150, blank=True,
                           help_text=gettext_lazy("Ex. : PC de l'accueil, MacBook de Julie."))
    client = models.ForeignKey("clients.Client", on_delete=models.CASCADE, null=True, blank=True,
                               related_name="postes_distance")
    contact = models.ForeignKey("clients.Contact", on_delete=models.SET_NULL, null=True, blank=True,
                                related_name="postes_distance", verbose_name=gettext_lazy("utilisé par"))
    note = models.CharField(max_length=300, blank=True)
    source = models.CharField(max_length=12, choices=Source.choices, default=Source.EQUIPE)
    a_verifier = models.BooleanField(
        gettext_lazy("à vérifier"), default=False,
        help_text=gettext_lazy("Donné sans connexion : confirmer avec la personne avant d'accepter ce qu'affiche l'écran."))
    ticket_origine = models.ForeignKey("support.Ticket", on_delete=models.SET_NULL, null=True, blank=True,
                                       related_name="postes_distance", editable=False)
    cree_le = models.DateTimeField(auto_now_add=True)
    derniere_prise_le = models.DateTimeField(gettext_lazy("dernière prise en main"), null=True, blank=True, editable=False)
    derniere_prise_par = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True,
                                           blank=True, editable=False, related_name="+")

    class Meta:
        ordering = ["client__nom", "nom", "identifiant"]
        constraints = [models.UniqueConstraint(fields=["outil", "identifiant"], name="poste_distance_unique")]
        verbose_name = gettext_lazy("poste de prise en main")
        verbose_name_plural = gettext_lazy("postes de prise en main")

    def __str__(self):
        return f"{self.nom or 'Poste'} ({self.get_outil_display()} {self.id_lisible})"

    @property
    def id_lisible(self):
        return id_lisible(self.identifiant)

    @property
    def libelle(self):
        return self.nom or ((_("Poste de %(contact)s") % {"contact": self.contact}) if self.contact else _("Poste sans nom"))

    def clean(self):
        self.identifiant = normaliser_id(self.identifiant, self.outil)
