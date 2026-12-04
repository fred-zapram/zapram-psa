"""Module support de Zapram PSA, inspiré de Freshservice et taillé pour une petite structure.

Ticket (ASK-0001) → Messages (réponses, notes internes, messages du client)
→ Pièces jointes (dossier Nextcloud du client) ; Saisies de temps décomptées
des forfaits d'heures prépayés ; politiques SLA en heures ouvrées ; réponses
types ; base de connaissances ; règles d'automatisation ; accès au portail.
"""
import math
import re
from datetime import timedelta

from django.conf import settings
from django.core.exceptions import ValidationError
from django.db import models, transaction
from django.db.models import Max, Q, Sum
from django.utils import timezone
from django.utils.text import slugify

from config.theme import societe_nom
from clients.models import Client, Contact, Contrat, Site

from . import heures_ouvrees
from .stockage import chemin_piece_jointe, stockage_pieces_jointes
from django.utils.formats import date_format
from django.utils.translation import gettext as _, gettext_lazy



# Préfixe des tickets : ASK (demandes de support et demandes de changement).
# D'anciens préfixes (SUPPORT_PREFIXES_ANCIENS) restent reconnus pour les fils de mails et liens déjà en cours.
PREFIXE_TICKET = "ASK"
PREFIXES_RECONNUS = (PREFIXE_TICKET, *(p for p in settings.SUPPORT_PREFIXES_ANCIENS if p != PREFIXE_TICKET))
REF_TICKET = re.compile(r"\[?\b(?:%s)-(\d{1,6})\]?" % "|".join(PREFIXES_RECONNUS), re.I)


def numero_de_reference(texte):
    """« ASK-0042 », « zap-42 » ou « 42 » → 42 ; None si ce n'est pas une référence."""
    t = str(texte or "").strip().upper()
    for prefixe in PREFIXES_RECONNUS:
        t = t.removeprefix(prefixe + "-")
    t = t.lstrip("0")
    return int(t) if t.isdigit() else None

class Categorie(models.Model):
    """Catégorie de ticket, sur deux niveaux (ex. Messagerie › Outlook)."""
    nom = models.CharField(max_length=100)
    parent = models.ForeignKey("self", on_delete=models.CASCADE, null=True, blank=True,
                               related_name="sous_categories", verbose_name=gettext_lazy("catégorie parente"))
    visible_portail = models.BooleanField(gettext_lazy("proposée sur le portail"), default=True)
    ordre = models.PositiveSmallIntegerField(default=0)

    class Meta:
        ordering = ["parent__nom", "ordre", "nom"]
        verbose_name = gettext_lazy("catégorie")
        unique_together = [("parent", "nom")]

    def __str__(self):
        return f"{self.parent.nom} › {self.nom}" if self.parent_id else self.nom

    def clean(self):
        if self.parent_id and self.parent.parent_id:
            raise ValidationError({"parent": _("Deux niveaux au plus.")})


class Niveau(models.IntegerChoices):
    """Niveau de support : le 1 prend les demandes, le 2 reçoit ce qu'on lui escalade."""
    N1 = 1, gettext_lazy("Niveau 1")
    N2 = 2, gettext_lazy("Niveau 2")


class Priorite(models.IntegerChoices):
    BASSE = 1, gettext_lazy("Basse")
    NORMALE = 2, gettext_lazy("Normale")
    HAUTE = 3, gettext_lazy("Haute")
    URGENTE = 4, gettext_lazy("Urgente")


class PolitiqueSLA(models.Model):
    """Délais de première réponse et de résolution pour une priorité.

    La politique la plus précise l'emporte : celle qui vise le type de client
    du ticket, sinon celle qui vaut pour tous.
    """
    nom = models.CharField(max_length=100)
    priorite = models.PositiveSmallIntegerField(gettext_lazy("priorité"), choices=Priorite.choices)
    type_client = models.CharField(gettext_lazy("type de client"), max_length=4, choices=Client.Type.choices, blank=True,
                                   help_text=gettext_lazy("Vide = tous les clients."))
    premiere_reponse_heures = models.DecimalField(gettext_lazy("première réponse (h)"), max_digits=6, decimal_places=2)
    resolution_heures = models.DecimalField(gettext_lazy("résolution (h)"), max_digits=6, decimal_places=2)
    heures_ouvrees = models.BooleanField(
        gettext_lazy("en heures ouvrées"), default=True,
        help_text=gettext_lazy("Décoché : le délai court jour et nuit, week-end compris."))
    actif = models.BooleanField(default=True)

    class Meta:
        ordering = ["-priorite", "type_client"]
        verbose_name = gettext_lazy("politique SLA")
        verbose_name_plural = gettext_lazy("politiques SLA")

    def __str__(self):
        return self.nom

    @classmethod
    def pour(cls, priorite, type_client):
        qs = cls.objects.filter(actif=True, priorite=priorite).filter(Q(type_client=type_client) | Q(type_client=""))
        return qs.order_by("-type_client").first()

    def echeance(self, depart, heures):
        duree = timedelta(hours=float(heures))
        if self.heures_ouvrees:
            return heures_ouvrees.ajouter(depart, duree)
        return depart + duree


class Ticket(models.Model):
    class Statut(models.TextChoices):
        NOUVEAU = "nouveau", gettext_lazy("Nouveau")
        OUVERT = "ouvert", gettext_lazy("En cours")
        ATTENTE_CLIENT = "attente_client", gettext_lazy("En attente du client")
        ATTENTE_TIERS = "attente_tiers", gettext_lazy("En attente d'un tiers")
        RESOLU = "resolu", gettext_lazy("Résolu")
        FERME = "ferme", gettext_lazy("Fermé")

    STATUTS_EN_PAUSE = {Statut.ATTENTE_CLIENT, Statut.ATTENTE_TIERS}
    STATUTS_TERMINES = {Statut.RESOLU, Statut.FERME}

    class Canal(models.TextChoices):
        MAIL = "mail", gettext_lazy("E-mail")
        PORTAIL = "portail", gettext_lazy("Portail client")
        TELEPHONE = "telephone", gettext_lazy("Téléphone")
        SUR_PLACE = "sur_place", gettext_lazy("Sur place")
        INTERNE = "interne", gettext_lazy("Interne")

    class Type(models.TextChoices):
        INCIDENT = "incident", gettext_lazy("Incident")
        DEMANDE = "demande", gettext_lazy("Demande de service")
        QUESTION = "question", gettext_lazy("Question")
        CHANGEMENT = "changement", gettext_lazy("Demande de changement")

    class Satisfaction(models.IntegerChoices):
        DECU = 1, gettext_lazy("Déçu")
        CORRECT = 2, gettext_lazy("Correct")
        RAVI = 3, gettext_lazy("Ravi")

    numero = models.PositiveIntegerField(gettext_lazy("numéro"), unique=True, editable=False)
    sujet = models.CharField(max_length=200)
    description = models.TextField(blank=True)
    client = models.ForeignKey(Client, on_delete=models.PROTECT, null=True, blank=True, related_name="tickets",
                               help_text=gettext_lazy("Vide pour un mail d'un expéditeur inconnu, à qualifier."))
    demandeur = models.ForeignKey(Contact, on_delete=models.SET_NULL, null=True, blank=True, related_name="tickets")
    demandeur_email = models.EmailField(gettext_lazy("e-mail du demandeur"), blank=True)
    site = models.ForeignKey(Site, on_delete=models.SET_NULL, null=True, blank=True, related_name="tickets",
                             help_text=gettext_lazy("Lieu d'intervention, pour les frais de déplacement."))
    canal = models.CharField(max_length=10, choices=Canal.choices, default=Canal.TELEPHONE)
    type = models.CharField(max_length=10, choices=Type.choices, default=Type.INCIDENT)
    categorie = models.ForeignKey(Categorie, on_delete=models.SET_NULL, null=True, blank=True,
                                  related_name="tickets", verbose_name=gettext_lazy("catégorie"))
    priorite = models.PositiveSmallIntegerField(gettext_lazy("priorité"), choices=Priorite.choices, default=Priorite.NORMALE)
    statut = models.CharField(max_length=15, choices=Statut.choices, default=Statut.NOUVEAU)
    assigne = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True,
                                related_name="tickets_assignes", verbose_name=gettext_lazy("assigné à"))
    intervenants = models.ManyToManyField(
        settings.AUTH_USER_MODEL, blank=True, related_name="tickets_suivis", verbose_name=gettext_lazy("autres intervenants"),
        help_text=gettext_lazy("Membres de l'équipe qui suivent le ticket et peuvent y répondre ; ils sont prévenus "
                  "quand le client écrit."))
    niveau = models.PositiveSmallIntegerField(choices=Niveau.choices, default=Niveau.N1)
    escalade_le = models.DateTimeField(gettext_lazy("escaladé le"), null=True, blank=True, editable=False)
    devis = models.ForeignKey(
        "commercial.Proposition", on_delete=models.SET_NULL, null=True, blank=True, related_name="tickets",
        help_text=gettext_lazy("Pour une demande de changement : le devis qui la couvre."))
    affaire = models.ForeignKey(
        "commercial.Opportunite", on_delete=models.SET_NULL, null=True, blank=True, related_name="tickets",
        editable=False, help_text=gettext_lazy("Affaire ouverte dans le pipeline pour une demande de changement hors contrat."))
    etiquettes = models.CharField(gettext_lazy("étiquettes"), max_length=200, blank=True, help_text=gettext_lazy("Séparées par des virgules."))
    # Facturation : rattaché à un contrat, sinon cumul mensuel si « facturable » (voir facturation/tickets.py)
    contrat = models.ForeignKey(Contrat, on_delete=models.SET_NULL, null=True, blank=True, related_name="tickets",
                                verbose_name="contrat",
                                help_text=gettext_lazy("Forfait d'heures, maintenance ou régie qui couvre ce ticket."))
    facturable = models.BooleanField(
        gettext_lazy("facturable au mois"), default=True,
        help_text=gettext_lazy("Sans contrat (ou forfait épuisé) : le temps et les déplacements entrent dans la facture "
                  "mensuelle du client. Décoché : non facturé."))
    lie_a = models.ManyToManyField("self", blank=True, verbose_name=gettext_lazy("tickets liés"))
    fusionne_dans = models.ForeignKey("self", on_delete=models.SET_NULL, null=True, blank=True,
                                      related_name="fusionnes", editable=False)
    probleme = models.ForeignKey("Probleme", on_delete=models.SET_NULL, null=True, blank=True,
                                 related_name="incidents", editable=False, verbose_name=gettext_lazy("problème"))

    sla = models.ForeignKey(PolitiqueSLA, on_delete=models.SET_NULL, null=True, blank=True, editable=False,
                            verbose_name=gettext_lazy("politique SLA"))
    premiere_reponse_due = models.DateTimeField(gettext_lazy("première réponse attendue"), null=True, blank=True, editable=False)
    resolution_due = models.DateTimeField(gettext_lazy("résolution attendue"), null=True, blank=True, editable=False)
    premiere_reponse_le = models.DateTimeField(gettext_lazy("première réponse le"), null=True, blank=True, editable=False)
    en_pause_depuis = models.DateTimeField(null=True, blank=True, editable=False)
    resolu_le = models.DateTimeField(gettext_lazy("résolu le"), null=True, blank=True, editable=False)
    ferme_le = models.DateTimeField(gettext_lazy("fermé le"), null=True, blank=True, editable=False)
    relance_le = models.DateTimeField(gettext_lazy("client relancé le"), null=True, blank=True, editable=False)
    alerte_sla_le = models.DateTimeField(null=True, blank=True, editable=False)

    satisfaction = models.PositiveSmallIntegerField(choices=Satisfaction.choices, null=True, blank=True,
                                                    editable=False)
    satisfaction_commentaire = models.TextField(blank=True, editable=False)

    cree_le = models.DateTimeField(gettext_lazy("créé le"), default=timezone.now, editable=False)
    modifie_le = models.DateTimeField(gettext_lazy("modifié le"), auto_now=True)

    class Meta:
        ordering = ["-numero"]
        indexes = [models.Index(fields=["statut", "priorite"])]

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        # Lire __dict__ et non l'attribut : une instance chargée avec des champs différés
        # (suppression en cascade, .only()) relancerait sinon un refresh_from_db qui
        # recrée un Ticket, donc __init__, à l'infini (RecursionError).
        self._statut_initial = self.__dict__.get("statut") if self.pk else None
        self._priorite_initiale = self.__dict__.get("priorite") if self.pk else None
        self._facturation_initiale = ((self.__dict__.get("client_id"), self.__dict__.get("contrat_id"),
                                       self.__dict__.get("facturable")) if self.pk else None)

    def __str__(self):
        return f"{self.reference} · {self.sujet}"

    @property
    def reference(self):
        return f"{PREFIXE_TICKET}-{self.numero:04d}" if self.numero else f"{PREFIXE_TICKET}-…"

    @property
    def est_ouvert(self):
        return self.statut not in self.STATUTS_TERMINES

    @property
    def email_contact(self):
        if self.demandeur and self.demandeur.email:
            return self.demandeur.email
        return self.demandeur_email

    def clean(self):
        if self.devis_id:
            if self.type != self.Type.CHANGEMENT:
                raise ValidationError({"devis": _("Seule une demande de changement se rattache à un devis.")})
            if self.client_id and self.devis.opportunite.client_id != self.client_id:
                raise ValidationError({"devis": _("Ce devis appartient à un autre client.")})

    def equipe(self):
        """Assigné puis autres intervenants : ceux qui travaillent sur le ticket."""
        gens = [self.assigne] if self.assigne_id else []
        if self.pk:
            gens += [u for u in self.intervenants.all() if u.pk != self.assigne_id]
        return gens

    @property
    def liste_etiquettes(self):
        return [e.strip() for e in self.etiquettes.split(",") if e.strip()]

    def ajouter_etiquette(self, etiquette):
        if etiquette and etiquette not in self.liste_etiquettes:
            self.etiquettes = ", ".join(self.liste_etiquettes + [etiquette])

    # --- SLA ----------------------------------------------------------------
    def calculer_sla(self):
        type_client = self.client.type if self.client_id else ""
        self.sla = PolitiqueSLA.pour(self.priorite, type_client)
        if not self.sla:
            self.premiere_reponse_due = self.resolution_due = None
            return
        self.premiere_reponse_due = self.sla.echeance(self.cree_le, self.sla.premiere_reponse_heures)
        self.resolution_due = self.sla.echeance(self.cree_le, self.sla.resolution_heures)

    def _decaler_resolution(self, depuis, jusqu_a):
        """La pause arrête l'horloge : l'échéance recule d'autant, sauf si elle était déjà dépassée."""
        if not self.resolution_due or self.resolution_due <= depuis:
            return
        if self.sla and self.sla.heures_ouvrees:
            reste = heures_ouvrees.duree_entre(depuis, self.resolution_due)
            self.resolution_due = heures_ouvrees.ajouter(jusqu_a, reste)
        else:
            self.resolution_due += jusqu_a - depuis

    def etat_sla(self, maintenant=None):
        """'depasse', 'bientot' (moins de 2 h), 'ok', 'pause' ou '' (pas de SLA ou terminé)."""
        if not self.est_ouvert or not self.resolution_due:
            return ""
        if self.en_pause_depuis:
            return "pause"
        maintenant = maintenant or timezone.now()
        echeances = [self.resolution_due]
        if not self.premiere_reponse_le and self.premiere_reponse_due:
            echeances.append(self.premiere_reponse_due)
        prochaine = min(echeances)
        if prochaine < maintenant:
            return "depasse"
        if prochaine - maintenant < timedelta(hours=2):
            return "bientot"
        return "ok"

    @property
    def prochaine_echeance(self):
        if not self.premiere_reponse_le and self.premiere_reponse_due:
            return self.premiere_reponse_due
        return self.resolution_due

    # --- Enregistrement et cycle de vie -------------------------------------
    def appliquer_statut(self, maintenant=None):
        maintenant = maintenant or timezone.now()
        ancien = self._statut_initial
        if self.statut == ancien:
            return
        if self.statut in self.STATUTS_EN_PAUSE and not self.en_pause_depuis:
            self.en_pause_depuis = maintenant
        if self.statut not in self.STATUTS_EN_PAUSE and self.en_pause_depuis:
            self._decaler_resolution(self.en_pause_depuis, maintenant)
            self.en_pause_depuis = None
            self.alerte_sla_le = None
        if self.statut == self.Statut.RESOLU and not self.resolu_le:
            self.resolu_le = maintenant
        if self.statut == self.Statut.FERME:
            self.ferme_le = self.ferme_le or maintenant
            self.resolu_le = self.resolu_le or maintenant
        if self.statut not in self.STATUTS_TERMINES:
            self.resolu_le = self.ferme_le = None
        if self.statut != self.Statut.ATTENTE_CLIENT:
            self.relance_le = None

    def save(self, *args, **kwargs):
        nouveau = self.pk is None
        if self.demandeur_id and not self.demandeur_email:
            self.demandeur_email = self.demandeur.email
        if kwargs.get("update_fields") is None:
            self._choisir_contrat()
        if nouveau:
            with transaction.atomic():
                self.numero = (Ticket.objects.select_for_update().aggregate(m=Max("numero"))["m"] or 0) + 1
                self.calculer_sla()
                if self.statut in self.STATUTS_EN_PAUSE:
                    self.en_pause_depuis = self.cree_le
                super().save(*args, **kwargs)
        else:
            if self.priorite != self._priorite_initiale:
                self.calculer_sla()
            self.appliquer_statut()
            super().save(*args, **kwargs)
        self._statut_initial = self.statut
        self._priorite_initiale = self.priorite
        facturation = (self.client_id, self.contrat_id, self.facturable)
        if not nouveau and self._facturation_initiale is not None and facturation != self._facturation_initiale:
            self.reaffecter_temps()
        self._facturation_initiale = facturation

    # --- Facturation --------------------------------------------------------
    def _choisir_contrat(self):
        """Contrat d'un autre client retiré ; à la création (ou au changement de client), le contrat de
        support en cours du client est proposé d'office."""
        if self.contrat_id and self.contrat.client_id != self.client_id:
            self.contrat = None
        client_change = self.pk is None or (self._facturation_initiale or (None,))[0] != self.client_id
        if client_change and not self.contrat_id and self.client_id:
            self.contrat = contrat_de_support(self.client, timezone.localdate(self.cree_le))

    @property
    def mode_facturation(self):
        """'forfait' (heures prépayées), 'contrat' (inclus), 'mensuel' (cumul du mois) ou 'non_facture'."""
        if self.contrat_id:
            if self.contrat.type == Contrat.Type.HEURES:
                return "forfait"
            return "contrat" if self.contrat.couvre_le_temps else "mensuel"
        return "mensuel" if self.facturable else "non_facture"

    MODES_FACTURATION = {
        "forfait": gettext_lazy("Décompté du forfait d'heures"),
        "contrat": gettext_lazy("Inclus au contrat"),
        "mensuel": gettext_lazy("Cumul mensuel facturable"),
        "non_facture": gettext_lazy("Non facturé"),
    }

    @property
    def mode_facturation_texte(self):
        return self.MODES_FACTURATION[self.mode_facturation]

    def reaffecter_temps(self):
        """Contrat ou case « facturable » changés : le temps pas encore facturé suit la nouvelle règle."""
        a_revoir = self.saisies_temps.filter(facture__isnull=True)
        a_revoir.update(forfait=None, hors_forfait_min=0)  # puis réaffectées dans l'ordre, solde à jour
        for saisie in a_revoir.order_by("date", "id"):
            saisie.forfait = saisie.forfait_pour()
            saisie.hors_forfait_min = saisie.calculer_hors_forfait()
            SaisieTemps.objects.filter(pk=saisie.pk).update(forfait=saisie.forfait,
                                                            hors_forfait_min=saisie.hors_forfait_min)

    # --- Forfait d'heures ---------------------------------------------------
    def forfait_actif(self, jour=None):
        if not self.client_id:
            return None
        return forfait_actif(self.client, jour)


class Message(models.Model):
    class Type(models.TextChoices):
        REPONSE = "reponse", gettext_lazy("Réponse au client")
        NOTE = "note", gettext_lazy("Note interne")
        CLIENT = "client", gettext_lazy("Message du client")
        SYSTEME = "systeme", gettext_lazy("Événement")

    ticket = models.ForeignKey(Ticket, on_delete=models.CASCADE, related_name="messages")
    type = models.CharField(max_length=10, choices=Type.choices)
    texte = models.TextField()
    auteur = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True,
                               related_name="+")
    auteur_contact = models.ForeignKey(Contact, on_delete=models.SET_NULL, null=True, blank=True, related_name="+")
    auteur_email = models.EmailField(blank=True)
    message_id = models.CharField(gettext_lazy("Message-ID"), max_length=300, blank=True, db_index=True)
    cree_le = models.DateTimeField(default=timezone.now)

    class Meta:
        ordering = ["cree_le", "id"]

    def __str__(self):
        return (_("%(reference)s · %(get_type_display)s du %(cree_le)s") % {"reference": self.ticket.reference, "get_type_display": self.get_type_display(), "cree_le": date_format(timezone.localtime(self.cree_le), "SHORT_DATETIME_FORMAT")})

    @property
    def visible_client(self):
        return self.type in (self.Type.REPONSE, self.Type.CLIENT)

    @property
    def nom_auteur(self):
        if self.auteur:
            return self.auteur.get_full_name() or self.auteur.get_username()
        if self.auteur_contact:
            return str(self.auteur_contact)
        return self.auteur_email or societe_nom()


def entete_note(auteur, quand=None):
    """Ligne qui ouvre une entrée de la note privée : « ▸ 04/12/2026 14:05 · Prénom Nom »."""
    quand = timezone.localtime(quand or timezone.now())
    qui = (auteur.get_full_name() or auteur.get_username()) if auteur else settings.PSA_SOCIETE_NOM
    return f"▸ {date_format(quand, 'SHORT_DATETIME_FORMAT')} · {qui}"


class NotePrivee(models.Model):
    """La note privée du ticket : une seule par ticket, jamais visible du client.

    C'est la synthèse du dossier, tenue par les techniciens (actions faites, sessions à distance, rappels…).
    Chaque enregistrement garde une version, pour savoir qui a écrit quoi et revenir en arrière."""
    ticket = models.OneToOneField(Ticket, on_delete=models.CASCADE, related_name="note_privee")
    texte = models.TextField(gettext_lazy("texte"), blank=True)
    modifie_le = models.DateTimeField(gettext_lazy("modifiée le"), default=timezone.now)
    modifie_par = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True,
                                    related_name="+", verbose_name=gettext_lazy("modifiée par"))

    class Meta:
        verbose_name = gettext_lazy("note privée")
        verbose_name_plural = gettext_lazy("notes privées")

    def __str__(self):
        return f"{self.ticket.reference} · {self._meta.verbose_name}"

    @property
    def derniere_version(self):
        return self.versions.first()


class VersionNotePrivee(models.Model):
    """Historique de la note privée : le texte complet après chaque enregistrement."""
    note = models.ForeignKey(NotePrivee, on_delete=models.CASCADE, related_name="versions",
                             verbose_name=gettext_lazy("note privée"))
    texte = models.TextField(gettext_lazy("texte"), blank=True)
    auteur = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True,
                               related_name="+", verbose_name=gettext_lazy("auteur"))
    cree_le = models.DateTimeField(gettext_lazy("enregistrée le"), default=timezone.now)

    class Meta:
        ordering = ["-cree_le", "-id"]
        verbose_name = gettext_lazy("version de la note privée")
        verbose_name_plural = gettext_lazy("versions de la note privée")

    def __str__(self):
        return f"{self.note} · {self.cree_le:%Y-%m-%d %H:%M}"


class PieceJointe(models.Model):
    message = models.ForeignKey(Message, on_delete=models.CASCADE, related_name="pieces_jointes")
    fichier = models.FileField(upload_to=chemin_piece_jointe, storage=stockage_pieces_jointes, max_length=500)
    nom = models.CharField(max_length=255)
    taille = models.PositiveIntegerField(default=0)
    type_mime = models.CharField(max_length=100, blank=True)

    class Meta:
        verbose_name = gettext_lazy("pièce jointe")
        verbose_name_plural = gettext_lazy("pièces jointes")

    def __str__(self):
        return self.nom


def forfait_actif(client, jour=None):
    """Forfait d'heures prépayé en cours de validité qui a encore du solde, le plus ancien d'abord."""
    jour = jour or timezone.localdate()
    forfaits = (Contrat.objects.filter(client=client, type=Contrat.Type.HEURES, debut__lte=jour)
                .filter(Q(fin__isnull=True) | Q(fin__gte=jour)).order_by("debut", "id"))
    for f in forfaits:
        if solde_forfait_minutes(f) > 0:
            return f
    return None


def contrat_de_support(client, jour=None):
    """Contrat en cours qui couvre le support du client : maintenance, sinon forfait d'heures qui a du solde,
    sinon régie. Les forfaits de prestation (projets) ne sont jamais choisis d'office."""
    jour = jour or timezone.localdate()
    en_cours = (Contrat.objects.filter(client=client, debut__lte=jour)
                .filter(Q(fin__isnull=True) | Q(fin__gte=jour)).order_by("debut", "id"))
    par_type = {}
    for c in en_cours:
        par_type.setdefault(c.type, []).append(c)
    if par_type.get(Contrat.Type.MAINTENANCE):
        return par_type[Contrat.Type.MAINTENANCE][0]
    for c in par_type.get(Contrat.Type.HEURES, []):
        if solde_forfait_minutes(c) > 0:
            return c
    return (par_type.get(Contrat.Type.REGIE) or [None])[0]


def consommation_forfait_minutes(contrat, sauf=None):
    """Minutes décomptées du forfait (le dépassement d'une saisie qui franchit le solde n'en fait pas partie)."""
    qs = contrat.saisies_temps.filter(facturable=True)
    if sauf is not None:
        qs = qs.exclude(pk=sauf)
    t = qs.aggregate(t=Sum("duree_facturee_min"), h=Sum("hors_forfait_min"))
    return (t["t"] or 0) - (t["h"] or 0)


def solde_forfait_minutes(contrat):
    return int(contrat.heures_incluses * 60) - consommation_forfait_minutes(contrat)


def fin_forfait_par_defaut(debut):
    """Un forfait prépayé vaut un an : du 15/03/2027 au 14/03/2028 inclus."""
    try:
        anniversaire = debut.replace(year=debut.year + 1)
    except ValueError:  # 29 février
        anniversaire = debut.replace(year=debut.year + 1, day=28)
    return anniversaire - timedelta(days=1)


def conditions_arrondi(contrat):
    """Conditions du contrat qui fixent l'arrondi du temps (option contrats_recurrents), ou None."""
    if contrat is None:
        return None
    from facturation.models import ConditionsContrat, option_active
    if not option_active("contrats_recurrents"):
        return None
    try:
        return contrat.conditions
    except ConditionsContrat.DoesNotExist:
        return None


def arrondir_duree(minutes, mode, contrat=None):
    """Durée facturée : au quart d'heure entamé, et une heure au moins sur place.

    Avec l'option contrats_recurrents, un contrat peut fixer ses propres règles (pas de 5 min,
    première heure indivisible…)."""
    conditions = conditions_arrondi(contrat)
    if conditions is not None:
        return conditions.arrondir(minutes, mode == SaisieTemps.Mode.SUR_PLACE)
    if minutes <= 0:
        return 0
    quarts = math.ceil(minutes / 15) * 15
    if mode == SaisieTemps.Mode.SUR_PLACE:
        return max(60, quarts)
    return quarts


class SaisieTemps(models.Model):
    class Mode(models.TextChoices):
        DISTANCE = "distance", gettext_lazy("À distance")
        SUR_PLACE = "sur_place", gettext_lazy("Sur place")

    ticket = models.ForeignKey(Ticket, on_delete=models.CASCADE, related_name="saisies_temps")
    intervenant = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True,
                                    related_name="+")
    date = models.DateField(default=timezone.localdate)
    mode = models.CharField(max_length=10, choices=Mode.choices, default=Mode.DISTANCE)
    duree_reelle_min = models.PositiveIntegerField(gettext_lazy("durée réelle (min)"))
    duree_facturee_min = models.PositiveIntegerField(gettext_lazy("durée décomptée (min)"), editable=False, default=0)
    facturable = models.BooleanField(default=True)
    forfait = models.ForeignKey(Contrat, on_delete=models.SET_NULL, null=True, blank=True,
                                related_name="saisies_temps", limit_choices_to={"type": Contrat.Type.HEURES},
                                help_text=gettext_lazy("Rempli automatiquement avec le forfait en cours du client."))
    frais_deplacement = models.DecimalField(
        gettext_lazy("frais de déplacement"), max_digits=8, decimal_places=2, null=True, blank=True,
        help_text=gettext_lazy("Repris de la grille selon le site du ticket. Vide = sans frais ou sur devis."))
    description = models.CharField(max_length=300, blank=True)
    hors_forfait_min = models.PositiveIntegerField(
        gettext_lazy("dépassement du forfait (min)"), default=0, editable=False,
        help_text=gettext_lazy("Part de la durée décomptée qui dépassait le solde du forfait : facturée au mois."))
    facture = models.ForeignKey("facturation.Facture", on_delete=models.SET_NULL, null=True, blank=True,
                                editable=False, related_name="saisies_temps",
                                help_text=gettext_lazy("Facture mensuelle qui a repris ce temps ou ce déplacement."))

    class Meta:
        ordering = ["-date", "-id"]
        verbose_name = gettext_lazy("saisie de temps")
        verbose_name_plural = gettext_lazy("temps passé")

    def __str__(self):
        return (_("%(reference)s · %(duree_facturee_min)s min (%(date)s)") % {"reference": self.ticket.reference, "duree_facturee_min": self.duree_facturee_min, "date": date_format(self.date, "SHORT_DATE_FORMAT")})

    def save(self, *args, **kwargs):
        if self._state.adding and not self.forfait_id:
            self.forfait = self.forfait_pour()
        self.duree_facturee_min = arrondir_duree(self.duree_reelle_min, self.mode, self.contrat_arrondi)
        if self._state.adding:
            self.hors_forfait_min = self.calculer_hors_forfait()
            if self.mode == self.Mode.SUR_PLACE and self.frais_deplacement is None and self.ticket.site_id:
                self.frais_deplacement = self.ticket.site.prix_deplacement()
        super().save(*args, **kwargs)

    @property
    def duree_texte(self):
        return duree_lisible(self.duree_facturee_min)

    @property
    def contrat_arrondi(self):
        """Contrat dont les règles d'arrondi s'appliquent : celui du ticket, sinon le forfait décompté."""
        return self.ticket.contrat if self.ticket.contrat_id else (self.forfait if self.forfait_id else None)

    def calculer_hors_forfait(self):
        if not self.forfait_id:
            return 0
        solde = int(self.forfait.heures_incluses * 60) - consommation_forfait_minutes(self.forfait, sauf=self.pk)
        return max(0, self.duree_facturee_min - max(solde, 0))

    def forfait_pour(self):
        """Forfait d'heures à décompter : celui du ticket tant qu'il a du solde ; sans contrat, le forfait en
        cours du client (sauf ticket non facturé). Rien pour un contrat de maintenance ou de régie."""
        t = self.ticket
        if not self.facturable or not t.client_id:
            return None
        if t.contrat_id:
            if t.contrat.type != Contrat.Type.HEURES:
                return None
            if solde_forfait_minutes(t.contrat) > 0:
                return t.contrat
            return None  # forfait épuisé : le dépassement passe au cumul mensuel
        if not t.facturable:
            return None
        return forfait_actif(t.client, self.date)

    @property
    def etat_facturation(self):
        """(code, libellé) : où va ce temps. Codes : facture, forfait, contrat, mensuel, non_facture."""
        from facturation.tickets import a_facturer
        if self.facture_id:
            return "facture", "facturé"
        temps, deplacement = a_facturer(self)
        if self.forfait_id:
            if temps:
                return "forfait", (_("forfait, %(duree_lisible)s de dépassement à facturer") % {"duree_lisible": duree_lisible(self.hors_forfait_min)})
            return "forfait", "forfait"
        if temps or deplacement:
            return "mensuel", _("à facturer") if temps else _("déplacement à facturer")
        if self.facturable and self.ticket.mode_facturation == "contrat":
            return "contrat", _("inclus au contrat")
        return "non_facture", _("non facturé")


def duree_lisible(minutes):
    signe = "-" if minutes < 0 else ""
    h, m = divmod(abs(int(minutes)), 60)
    return f"{signe}{h} h {m:02d}" if h else f"{signe}{m} min"


class ReponseType(models.Model):
    """Texte prêt à l'emploi. Variables : {prenom}, {client}, {ticket}, {sujet}, {portail}."""
    titre = models.CharField(max_length=100)
    texte = models.TextField()
    categorie = models.ForeignKey(Categorie, on_delete=models.SET_NULL, null=True, blank=True,
                                  verbose_name=gettext_lazy("catégorie"))

    class Meta:
        ordering = ["titre"]
        verbose_name = gettext_lazy("réponse type")
        verbose_name_plural = gettext_lazy("réponses types")

    def __str__(self):
        return self.titre

    def rendre(self, ticket):
        prenom = ticket.demandeur.prenom if ticket.demandeur and ticket.demandeur.prenom else ""
        valeurs = {"prenom": prenom, "client": ticket.client.nom if ticket.client else "",
                   "ticket": ticket.reference, "sujet": ticket.sujet, "portail": settings.SUPPORT_PORTAIL_URL}
        texte = self.texte
        for cle, val in valeurs.items():
            texte = texte.replace("{" + cle + "}", val)
        return texte


class CategorieArticle(models.Model):
    nom = models.CharField(max_length=100, unique=True)
    description = models.CharField(max_length=200, blank=True)
    ordre = models.PositiveSmallIntegerField(default=0)

    class Meta:
        ordering = ["ordre", "nom"]
        verbose_name = gettext_lazy("rubrique d'aide")
        verbose_name_plural = gettext_lazy("rubriques d'aide")

    def __str__(self):
        return self.nom


class Article(models.Model):
    class Statut(models.TextChoices):
        BROUILLON = "brouillon", gettext_lazy("Brouillon")
        PUBLIE = "publie", gettext_lazy("Publié")

    class Visibilite(models.TextChoices):
        CLIENTS = "clients", gettext_lazy("Clients (portail)")
        INTERNE = "interne", gettext_lazy("Interne seulement")

    titre = models.CharField(max_length=200)
    slug = models.SlugField(max_length=200, unique=True, blank=True)
    rubrique = models.ForeignKey(CategorieArticle, on_delete=models.SET_NULL, null=True, blank=True,
                                 related_name="articles")
    resume = models.CharField(gettext_lazy("résumé"), max_length=300, blank=True)
    contenu = models.TextField(help_text=gettext_lazy("Texte simple : une ligne vide sépare les paragraphes."))
    mots_cles = models.CharField(gettext_lazy("mots-clés"), max_length=200, blank=True,
                                 help_text=gettext_lazy("Servent à suggérer l'article quand un client écrit sa demande."))
    statut = models.CharField(max_length=10, choices=Statut.choices, default=Statut.BROUILLON)
    visibilite = models.CharField(gettext_lazy("visibilité"), max_length=10, choices=Visibilite.choices,
                                  default=Visibilite.CLIENTS)
    vues = models.PositiveIntegerField(default=0, editable=False)
    utile_oui = models.PositiveIntegerField("utile", default=0, editable=False)
    utile_non = models.PositiveIntegerField(gettext_lazy("pas utile"), default=0, editable=False)
    modifie_le = models.DateTimeField(gettext_lazy("mis à jour le"), auto_now=True)

    class Meta:
        ordering = ["rubrique__ordre", "titre"]
        verbose_name = gettext_lazy("article d'aide")
        verbose_name_plural = gettext_lazy("base de connaissances")

    def __str__(self):
        return self.titre

    def save(self, *args, **kwargs):
        if not self.slug:
            base = slugify(self.titre)[:180] or "article"
            slug, n = base, 2
            while Article.objects.filter(slug=slug).exclude(pk=self.pk).exists():
                slug, n = f"{base}-{n}", n + 1
            self.slug = slug
        super().save(*args, **kwargs)

    @classmethod
    def publics(cls):
        return cls.objects.filter(statut=cls.Statut.PUBLIE, visibilite=cls.Visibilite.CLIENTS)

    @classmethod
    def rechercher(cls, texte, qs=None):
        qs = cls.publics() if qs is None else qs
        mots = [m for m in re.findall(r"\w+", texte.lower()) if len(m) > 3][:8]
        if not mots:
            return qs.none()
        filtre = Q()
        for mot in mots:
            filtre |= Q(titre__icontains=mot) | Q(mots_cles__icontains=mot) | Q(resume__icontains=mot)
        return qs.filter(filtre).distinct()


class RegleAutomatique(models.Model):
    """Règle appliquée à la création d'un ticket : si toutes les conditions remplies sont vraies, agir."""
    nom = models.CharField(max_length=100)
    actif = models.BooleanField(default=True)
    ordre = models.PositiveSmallIntegerField(default=0)
    # Conditions (vide = indifférent)
    si_canal = models.CharField(gettext_lazy("si le canal est"), max_length=10, choices=Ticket.Canal.choices, blank=True)
    si_type_client = models.CharField(gettext_lazy("si le client est"), max_length=4, choices=Client.Type.choices, blank=True)
    si_mots = models.CharField(gettext_lazy("si le sujet ou le texte contient"), max_length=200, blank=True,
                               help_text=gettext_lazy("Un des mots, séparés par des virgules (ex. : virus, rançon, piraté)."))
    si_client = models.ForeignKey(Client, on_delete=models.CASCADE, null=True, blank=True,
                                  verbose_name=gettext_lazy("si le client est précisément"), related_name="+")
    # Actions
    priorite = models.PositiveSmallIntegerField(gettext_lazy("mettre la priorité"), choices=Priorite.choices,
                                                null=True, blank=True)
    categorie = models.ForeignKey(Categorie, on_delete=models.SET_NULL, null=True, blank=True,
                                  verbose_name=gettext_lazy("mettre la catégorie"), related_name="+")
    type = models.CharField(gettext_lazy("mettre le type"), max_length=10, choices=Ticket.Type.choices, blank=True)
    etiquette = models.CharField(gettext_lazy("ajouter l'étiquette"), max_length=50, blank=True)
    assigner_a = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True,
                                   related_name="+", verbose_name=gettext_lazy("assigner à"))

    class Meta:
        ordering = ["ordre", "nom"]
        verbose_name = gettext_lazy("règle automatique")
        verbose_name_plural = gettext_lazy("règles automatiques")

    def __str__(self):
        return self.nom

    def correspond(self, ticket):
        if self.si_canal and ticket.canal != self.si_canal:
            return False
        if self.si_client_id and ticket.client_id != self.si_client_id:
            return False
        if self.si_type_client and (not ticket.client or ticket.client.type != self.si_type_client):
            return False
        if self.si_mots:
            texte = f"{ticket.sujet} {ticket.description}".lower()
            mots = [m.strip().lower() for m in self.si_mots.split(",") if m.strip()]
            if not any(m in texte for m in mots):
                return False
        return True

    def appliquer(self, ticket):
        if self.priorite:
            ticket.priorite = self.priorite
        if self.categorie_id:
            ticket.categorie = self.categorie
        if self.type:
            ticket.type = self.type
        if self.etiquette:
            ticket.ajouter_etiquette(self.etiquette)
        if self.assigner_a_id:
            ticket.assigne = self.assigner_a


class AccesPortail(models.Model):
    """Relie un compte Authentik externe (portail support) à un contact.

    Cloisonnement : un compte ne voit que les données des clients (entreprises) de son
    contact. Un utilisateur voit ses propres demandes ; un manager voit aussi celles de
    ses collègues, les devis et les factures, et peut demander l'arrivée ou le départ
    d'un collaborateur.
    """
    utilisateur = models.OneToOneField(settings.AUTH_USER_MODEL, on_delete=models.CASCADE,
                                       related_name="acces_portail")
    contact = models.ForeignKey(Contact, on_delete=models.CASCADE, related_name="acces_portail")
    voit_tout_le_client = models.BooleanField(
        "manager", default=False,
        help_text=gettext_lazy("Voit les demandes de ses collègues, les devis et les factures de son entreprise. "
                  "Sinon, seulement ses propres demandes."))
    actif = models.BooleanField(
        gettext_lazy("accès ouvert"), default=True, help_text=gettext_lazy("Décocher coupe l'accès au portail sans supprimer le compte."))

    class Meta:
        verbose_name = gettext_lazy("accès au portail")
        verbose_name_plural = gettext_lazy("accès au portail")

    def __str__(self):
        return f"{self.contact} ({self.utilisateur.email})"

    @property
    def manager(self):
        return self.voit_tout_le_client

    def clients(self):
        """Les entreprises du contact : la seule frontière du portail."""
        return self.contact.clients.all()

    def tickets(self):
        if self.manager:
            return Ticket.objects.filter(Q(client__in=self.clients()) | Q(demandeur=self.contact))
        return Ticket.objects.filter(demandeur=self.contact)

    def devis(self):
        """Devis envoyés aux entreprises du contact (jamais les brouillons) : managers seulement."""
        from commercial.models import Proposition
        if not self.manager:
            return Proposition.objects.none()
        return (Proposition.objects.filter(opportunite__client__in=self.clients())
                .exclude(statut=Proposition.Statut.BROUILLON))

    def factures(self):
        """Factures émises par Pennylane pour les entreprises du contact : managers seulement."""
        from integrations_pennylane.models import Document
        if not self.manager:
            return Document.objects.none()
        return Document.objects.filter(genre=Document.Genre.FACTURE, brouillon=False, client__in=self.clients())


class ProfilAgent(models.Model):
    """Réglages personnels d'un membre de l'équipe pour le support."""
    utilisateur = models.OneToOneField(settings.AUTH_USER_MODEL, on_delete=models.CASCADE,
                                       related_name="profil_support")
    page_rdv_support = models.CharField(
        gettext_lazy("page de rendez-vous de support"), max_length=200, blank=True,
        help_text=gettext_lazy("Votre type de rendez-vous de 15 minutes sur cal.diy, "
                  "par exemple « prenomnom/support-15min »."))
    niveau = models.PositiveSmallIntegerField(
        gettext_lazy("niveau de support"), choices=Niveau.choices, default=Niveau.N1,
        help_text=gettext_lazy("Niveau 2 : proposé en premier quand un ticket est escaladé."))

    class Meta:
        verbose_name = gettext_lazy("profil support")
        verbose_name_plural = gettext_lazy("profils support")

    def __str__(self):
        return str(self.utilisateur)


class InvitationPortail(models.Model):
    """Trace de l'invitation d'un contact au portail (compte créé dans Authentik, mail envoyé)."""
    contact = models.OneToOneField(Contact, on_delete=models.CASCADE, related_name="invitation_portail")
    compte_authentik = models.PositiveIntegerField(gettext_lazy("n° du compte Authentik"), null=True, blank=True)
    envoyee_le = models.DateTimeField(gettext_lazy("envoyée le"))
    envoyee_par = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL,
                                    related_name="+")
    manager = models.BooleanField(default=False, help_text=gettext_lazy("Rôle donné au compte à sa première connexion."))

    class Meta:
        verbose_name = gettext_lazy("invitation au portail")
        verbose_name_plural = gettext_lazy("invitations au portail")

    def __str__(self):
        return f"{self.contact} ({self.envoyee_le:%d/%m/%Y})"


# --- Problèmes (ITIL) ----------------------------------------------------------------------------
# Un problème est la cause commune de plusieurs incidents : même panne signalée par plusieurs
# personnes, ou incident qui revient. On le suit à part (PRB-0001) : symptôme, cause, contournement
# en attendant, puis résolution, qui peut résoudre d'un coup les incidents rattachés.
PREFIXE_PROBLEME = "PRB"


def numero_de_probleme(texte):
    """« PRB-0003 », « prb-3 » ou « 3 » → 3 ; None sinon."""
    t = str(texte or "").strip().upper().removeprefix(PREFIXE_PROBLEME + "-").lstrip("0")
    return int(t) if t.isdigit() else None


class Probleme(models.Model):
    class Statut(models.TextChoices):
        OUVERT = "ouvert", gettext_lazy("En analyse")
        ERREUR_CONNUE = "erreur_connue", gettext_lazy("Erreur connue")
        RESOLU = "resolu", gettext_lazy("Résolu")

    numero = models.PositiveIntegerField(gettext_lazy("numéro"), unique=True, editable=False)
    titre = models.CharField(max_length=200)
    symptome = models.TextField(gettext_lazy("symptôme"), blank=True, help_text=gettext_lazy("Ce que voient les utilisateurs."))
    cause = models.TextField("cause", blank=True, help_text=gettext_lazy("Cause trouvée (la renseigner passe le problème en "
                                                            "« erreur connue »)."))
    contournement = models.TextField(
        "contournement", blank=True,
        help_text=gettext_lazy("Solution provisoire, à donner aux clients en attendant la correction."))
    resolution = models.TextField(gettext_lazy("résolution"), blank=True, help_text=gettext_lazy("Correction appliquée."))
    statut = models.CharField(max_length=15, choices=Statut.choices, default=Statut.OUVERT)
    priorite = models.PositiveSmallIntegerField(gettext_lazy("priorité"), choices=Priorite.choices, default=Priorite.HAUTE)
    categorie = models.ForeignKey(Categorie, on_delete=models.SET_NULL, null=True, blank=True,
                                  related_name="problemes", verbose_name=gettext_lazy("catégorie"))
    responsable = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True,
                                    related_name="problemes", verbose_name="responsable")
    cree_par = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True,
                                 related_name="+", editable=False)
    cree_le = models.DateTimeField(gettext_lazy("créé le"), default=timezone.now, editable=False)
    modifie_le = models.DateTimeField(gettext_lazy("modifié le"), auto_now=True)
    resolu_le = models.DateTimeField(gettext_lazy("résolu le"), null=True, blank=True, editable=False)

    class Meta:
        ordering = ["-numero"]
        verbose_name = gettext_lazy("problème")

    def __str__(self):
        return f"{self.reference} · {self.titre}"

    @property
    def reference(self):
        return f"{PREFIXE_PROBLEME}-{self.numero:04d}" if self.numero else f"{PREFIXE_PROBLEME}-…"

    @property
    def est_ouvert(self):
        return self.statut != self.Statut.RESOLU

    def incidents_ouverts(self):
        return self.incidents.exclude(statut__in=Ticket.STATUTS_TERMINES)

    def save(self, *args, **kwargs):
        if self.statut == self.Statut.OUVERT and (self.cause or "").strip():
            self.statut = self.Statut.ERREUR_CONNUE
        if self.statut == self.Statut.RESOLU:
            self.resolu_le = self.resolu_le or timezone.now()
        else:
            self.resolu_le = None
        if self.pk is None:
            with transaction.atomic():
                self.numero = (Probleme.objects.select_for_update().aggregate(m=Max("numero"))["m"] or 0) + 1
                return super().save(*args, **kwargs)
        return super().save(*args, **kwargs)


class TempsProbleme(models.Model):
    """Temps passé à analyser un problème : suivi, jamais facturé aux clients."""
    probleme = models.ForeignKey(Probleme, on_delete=models.CASCADE, related_name="temps")
    intervenant = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True,
                                    related_name="+")
    date = models.DateField(default=timezone.localdate)
    duree_min = models.PositiveIntegerField(gettext_lazy("durée (min)"))
    description = models.CharField(max_length=300, blank=True)
    cree_le = models.DateTimeField(default=timezone.now, editable=False)

    class Meta:
        ordering = ["-date", "-cree_le"]

    @property
    def duree_texte(self):
        return duree_lisible(self.duree_min)
