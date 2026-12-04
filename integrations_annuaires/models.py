"""Annuaire d'un client (Entra ID, Google Workspace, SCIM, Active Directory) relié à ses contacts.

Une source par client. L'annuaire fait foi pour l'identité des personnes (nom, prénom, e-mail,
fonction, téléphones) ; le PSA garde ses propres données (rôle portail, notes, tickets).
Un départ dans l'annuaire marque le contact « parti » (jamais supprimé) et coupe son accès au portail.

Aucun secret de client n'est enregistré : Entra ID et Google Workspace passent par l'application
de l'exploitant (un seul secret, variable d'environnement) ; SCIM et Active Directory s'authentifient avec un
jeton propre au client dont le PSA ne garde que l'empreinte SHA-256.
"""
import hashlib
import secrets
import uuid

from django.db import models
from django.utils import timezone

from clients.models import Client, Contact
from django.utils.translation import gettext_lazy as _


def empreinte(jeton):
    return hashlib.sha256(jeton.encode()).hexdigest()


class SourceAnnuaire(models.Model):
    class Type(models.TextChoices):
        ENTRA = "entra", _("Microsoft 365 / Entra ID")
        GOOGLE = "google", _("Google Workspace")
        SCIM = "scim", _("Autre IDP en SCIM (Okta, JumpCloud, Authentik…)")
        AD = "ad", _("Active Directory sur site (script via Datto RMM)")

    client = models.OneToOneField(Client, on_delete=models.CASCADE, related_name="source_annuaire")
    type = models.CharField(max_length=10, choices=Type.choices, default=Type.ENTRA)
    active = models.BooleanField(_("synchronisation active"), default=True)
    locataire = models.CharField(
        _("locataire Entra ID"), max_length=200, blank=True,
        help_text=_("ID du locataire (GUID) ou domaine du client, ex. duval.fr ou duval.onmicrosoft.com."))
    admin_google = models.EmailField(
        _("administrateur Google"), blank=True,
        help_text=_("Compte administrateur du client que votre application emprunte, en lecture seule."))
    groupe = models.CharField(
        _("groupe à synchroniser"), max_length=200, blank=True,
        help_text=_("Vide : tous les comptes actifs. Entra : ID ou nom du groupe. Google : adresse du groupe. "
                  "SCIM et Active Directory : réglé côté client."))
    creer_contacts = models.BooleanField(
        _("créer les contacts manquants"), default=True,
        help_text=_("Sinon, seuls les contacts déjà présents (même e-mail) sont tenus à jour."))
    couper_portail = models.BooleanField(
        _("couper l'accès au portail au départ"), default=True)
    jeton_empreinte = models.CharField(max_length=64, blank=True, db_index=True, editable=False)
    jeton_indice = models.CharField(_("fin du jeton"), max_length=8, blank=True, editable=False)
    jeton_cree_le = models.DateTimeField(null=True, blank=True, editable=False)
    derniere_synchro = models.DateTimeField(_("dernière synchronisation"), null=True, blank=True)
    dernier_resultat = models.CharField(_("dernier résultat"), max_length=300, blank=True)
    en_erreur = models.BooleanField(default=False)

    class Meta:
        verbose_name = _("annuaire client")
        verbose_name_plural = _("annuaires clients")

    def __str__(self):
        return f"{self.get_type_display()} · {self.client}"

    @property
    def par_poussee(self):
        """SCIM et Active Directory : c'est le client qui envoie ses changements au PSA."""
        return self.type in (self.Type.SCIM, self.Type.AD)

    def nouveau_jeton(self):
        """Crée un jeton SCIM, n'en garde que l'empreinte et renvoie la valeur (affichée une seule fois)."""
        jeton = "zps_" + secrets.token_urlsafe(32)
        self.jeton_empreinte = empreinte(jeton)
        self.jeton_indice = jeton[-4:]
        self.jeton_cree_le = timezone.now()
        self.save(update_fields=["jeton_empreinte", "jeton_indice", "jeton_cree_le"])
        return jeton

    def noter(self, resultat, erreur=False):
        self.derniere_synchro = timezone.now()
        self.dernier_resultat = resultat[:300]
        self.en_erreur = erreur
        self.save(update_fields=["derniere_synchro", "dernier_resultat", "en_erreur"])


class MembreAnnuaire(models.Model):
    """Une personne de l'annuaire du client, reliée à un contact du PSA."""
    source = models.ForeignKey(SourceAnnuaire, on_delete=models.CASCADE, related_name="membres")
    contact = models.ForeignKey(Contact, on_delete=models.CASCADE, related_name="membres_annuaire")
    uuid = models.UUIDField(_("identifiant SCIM"), default=uuid.uuid4, unique=True, editable=False)
    id_externe = models.CharField(
        _("identifiant dans l'annuaire"), max_length=200,
        help_text=_("Entra : id de l'utilisateur ; Google : id ; SCIM : externalId ou userName ; AD : objectGUID."))
    identifiant = models.CharField(_("nom d'utilisateur"), max_length=200, blank=True)
    actif = models.BooleanField(default=True)
    donnees = models.JSONField(default=dict, blank=True)
    vu_le = models.DateTimeField(null=True, blank=True)
    parti_le = models.DateTimeField(null=True, blank=True)

    class Meta:
        verbose_name = _("membre d'annuaire")
        verbose_name_plural = _("membres d'annuaire")
        ordering = ["contact__nom", "contact__prenom"]
        constraints = [models.UniqueConstraint(fields=["source", "id_externe"], name="membre_annuaire_unique")]

    def __str__(self):
        return f"{self.contact} ({self.id_externe})"
