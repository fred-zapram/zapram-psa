"""Gestion commerciale (lot 2) : du premier contact à la signature.

Une Piste trie les demandes entrantes. Qualifiée, elle devient une
Opportunité, qui avance dans le pipeline (Étapes paramétrables). Les
Propositions chiffrent l'affaire à partir du catalogue de Prestations, et
les Activités (appels, mails, rendez-vous, tâches) portent les relances.
Une opportunité gagnée fait passer le client au statut « client ».
"""
from datetime import timedelta
from decimal import Decimal

from django.conf import settings
from django.core.exceptions import ValidationError
from django.core.validators import MaxValueValidator, MinValueValidator
from django.db import models
from django.db.models.signals import post_delete, post_save
from django.dispatch import receiver
from django.utils import timezone

from clients.models import Client, Contact
from django.utils.translation import gettext as _, gettext_lazy


class Piste(models.Model):
    class Statut(models.TextChoices):
        NOUVELLE = "nouvelle", gettext_lazy("Nouvelle")
        CONTACTEE = "contactee", gettext_lazy("Contactée")
        QUALIFIEE = "qualifiee", gettext_lazy("Qualifiée")
        ECARTEE = "ecartee", gettext_lazy("Écartée")

    nom = models.CharField(gettext_lazy("intitulé"), max_length=200,
                           help_text=gettext_lazy("Ex. « Boulangerie Martin : renouvellement des postes »."))
    societe = models.CharField(gettext_lazy("société"), max_length=200, blank=True,
                               help_text=gettext_lazy("Si la société n'a pas encore de fiche."))
    client = models.ForeignKey(Client, on_delete=models.SET_NULL, null=True, blank=True,
                               related_name="pistes", verbose_name=gettext_lazy("fiche client"))
    contact_nom = models.CharField("contact", max_length=200, blank=True)
    email = models.EmailField("e-mail", blank=True)
    telephone = models.CharField(gettext_lazy("téléphone"), max_length=30, blank=True)
    source = models.CharField(max_length=20, choices=Client.Source.choices, blank=True)
    statut = models.CharField(max_length=10, choices=Statut.choices, default=Statut.NOUVELLE)
    motif_ecart = models.CharField(gettext_lazy("motif d'écart"), max_length=200, blank=True)
    score = models.PositiveSmallIntegerField(
        default=50, help_text=gettext_lazy("De 0 (peu prometteuse) à 100 (à traiter tout de suite)."))
    besoin = models.TextField(gettext_lazy("besoin exprimé"), blank=True)
    responsable = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL,
                                    null=True, blank=True, related_name="pistes")
    cree_le = models.DateTimeField(gettext_lazy("reçue le"), auto_now_add=True)
    modifie_le = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["-cree_le"]

    def __str__(self):
        return self.nom

    def clean(self):
        if self.score is not None and self.score > 100:
            raise ValidationError({"score": _("Le score va de 0 à 100.")})
        if self.statut == self.Statut.ECARTEE and not self.motif_ecart:
            raise ValidationError({"motif_ecart": _("Indiquer pourquoi la piste est écartée.")})

    @property
    def nom_societe(self):
        return self.client.nom if self.client else self.societe

    @property
    def est_ouverte(self):
        return self.statut != self.Statut.ECARTEE and not self.opportunites.exists()

    def convertir(self, utilisateur=None):
        """Crée la fiche client (prospect) si besoin, le contact, puis l'opportunité."""
        client = self.client
        if client is None:
            client = Client.objects.create(
                nom=self.societe or self.contact_nom or self.nom, statut=Client.Statut.PROSPECT,
                source=self.source, email=self.email, telephone=self.telephone,
                responsable=self.responsable or utilisateur)
            self.client = client
        elif client.statut == Client.Statut.SUSPECT:
            client.statut = Client.Statut.PROSPECT
            client.save(update_fields=["statut", "modifie_le"])
        contact = None
        if self.contact_nom:
            prenom, _sep, nom = self.contact_nom.strip().partition(" ")
            if not nom:
                prenom, nom = "", prenom
            contact = client.contacts.filter(nom__iexact=nom, prenom__iexact=prenom).first()
            if contact is None:
                contact = Contact.objects.create(prenom=prenom, nom=nom, email=self.email,
                                                 telephone=self.telephone)
                contact.clients.add(client)
        self.statut = self.Statut.QUALIFIEE
        self.save()
        self.activites.filter(client__isnull=True).update(client=client)
        etape = Etape.objects.filter(nature=Etape.Nature.EN_COURS).first()
        return Opportunite.objects.create(
            client=client, intitule=self.nom, etape=etape, contact=contact, piste=self,
            responsable=self.responsable or utilisateur, notes=self.besoin)


class Etape(models.Model):
    class Nature(models.TextChoices):
        EN_COURS = "en_cours", gettext_lazy("En cours")
        GAGNEE = "gagnee", gettext_lazy("Gagnée")
        PERDUE = "perdue", gettext_lazy("Perdue")

    nom = models.CharField(max_length=50)
    ordre = models.PositiveSmallIntegerField(default=0)
    probabilite = models.PositiveSmallIntegerField(gettext_lazy("probabilité par défaut (%)"), default=10)
    nature = models.CharField(max_length=10, choices=Nature.choices, default=Nature.EN_COURS)

    class Meta:
        ordering = ["ordre"]
        verbose_name = gettext_lazy("étape du pipeline")
        verbose_name_plural = gettext_lazy("étapes du pipeline")

    def __str__(self):
        return self.nom

    @property
    def est_close(self):
        return self.nature != self.Nature.EN_COURS


class OpportuniteQuerySet(models.QuerySet):
    def ouvertes(self):
        return self.filter(etape__nature=Etape.Nature.EN_COURS)


class Opportunite(models.Model):
    client = models.ForeignKey(Client, on_delete=models.CASCADE, related_name="opportunites",
                               verbose_name="client")
    intitule = models.CharField(gettext_lazy("intitulé"), max_length=200)
    etape = models.ForeignKey(Etape, on_delete=models.PROTECT, related_name="opportunites",
                              verbose_name=gettext_lazy("étape"))
    contact = models.ForeignKey(Contact, on_delete=models.SET_NULL, null=True, blank=True,
                                related_name="opportunites")
    piste = models.ForeignKey(Piste, on_delete=models.SET_NULL, null=True, blank=True,
                              related_name="opportunites", verbose_name=gettext_lazy("piste d'origine"))
    montant_ht = models.DecimalField(gettext_lazy("montant ponctuel HT (€)"), max_digits=10, decimal_places=2,
                                     default=0)
    montant_mensuel = models.DecimalField(gettext_lazy("récurrent mensuel HT (€)"), max_digits=10,
                                          decimal_places=2, default=0)
    probabilite = models.PositiveSmallIntegerField(
        gettext_lazy("probabilité (%)"), null=True, blank=True,
        help_text=gettext_lazy("Vide = probabilité par défaut de l'étape."))
    cloture_prevue = models.DateField(gettext_lazy("clôture prévue"), null=True, blank=True)
    concurrents = models.CharField(max_length=200, blank=True)
    motif_perte = models.CharField(gettext_lazy("motif de perte"), max_length=200, blank=True)
    notes = models.TextField(blank=True)
    responsable = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL,
                                    null=True, blank=True, related_name="opportunites")
    position = models.PositiveIntegerField(default=0, editable=False)
    cree_le = models.DateTimeField(auto_now_add=True)
    modifie_le = models.DateTimeField(auto_now=True)
    close_le = models.DateField(gettext_lazy("close le"), null=True, blank=True, editable=False)

    objects = OpportuniteQuerySet.as_manager()

    class Meta:
        ordering = ["position", "-modifie_le"]
        verbose_name = gettext_lazy("opportunité")

    def __str__(self):
        return self.intitule

    def clean(self):
        if self.probabilite is not None and self.probabilite > 100:
            raise ValidationError({"probabilite": _("La probabilité va de 0 à 100 %.")})

    @property
    def proba(self):
        if self.etape.nature == Etape.Nature.GAGNEE:
            return 100
        if self.etape.nature == Etape.Nature.PERDUE:
            return 0
        return self.probabilite if self.probabilite is not None else self.etape.probabilite

    @property
    def valeur(self):
        """Valeur sur un an : ponctuel + 12 mois de récurrent."""
        return (self.montant_ht or 0) + 12 * (self.montant_mensuel or 0)

    @property
    def valeur_ponderee(self):
        return (self.valeur * Decimal(self.proba) / 100).quantize(Decimal("1"))

    @property
    def est_endormie(self):
        """Affaire en cours sans aucune activité prévue."""
        if self.etape.est_close:
            return False
        return not self.activites.filter(fait=False).exists()

    @property
    def proposition_de_reference(self):
        """Proposition dont les totaux font le montant de l'affaire.

        La dernière acceptée s'il y en a une, sinon la dernière version non refusée
        (brouillon compris). Une proposition sans ligne ne compte pas. Aucune :
        le montant reste celui saisi à la main.
        """
        retenues = [p for p in self.propositions.all()
                    if p.statut != Proposition.Statut.REFUSEE and p.lignes.all()]
        if not retenues:
            return None
        return max(retenues, key=lambda p: (p.statut == Proposition.Statut.ACCEPTEE, p.version, p.pk))

    def synchroniser_montants(self):
        """Recopie les totaux de la proposition de référence ; renvoie True si le montant a changé."""
        ref = self.proposition_de_reference
        if ref is None:
            return False
        ponctuel, mensuel = ref.total_ponctuel, ref.total_mensuel
        if (self.montant_ht, self.montant_mensuel) == (ponctuel, mensuel):
            return False
        self.montant_ht, self.montant_mensuel = ponctuel, mensuel
        self.modifie_le = timezone.now()
        Opportunite.objects.filter(pk=self.pk).update(
            montant_ht=ponctuel, montant_mensuel=mensuel, modifie_le=self.modifie_le)
        return True

    def changer_etape(self, etape):
        """Passe l'affaire à une autre étape. Gagnée : le prospect devient client."""
        self.etape = etape
        self.close_le = timezone.localdate() if etape.est_close else None
        self.save()
        if etape.nature == Etape.Nature.GAGNEE and self.client.statut != Client.Statut.CLIENT:
            self.client.statut = Client.Statut.CLIENT
            self.client.save(update_fields=["statut", "modifie_le"])


class Prestation(models.Model):
    class Unite(models.TextChoices):
        HEURE = "heure", "heure"
        FORFAIT = "forfait", "forfait"
        POSTE_MOIS = "poste_mois", gettext_lazy("poste / mois")
        MOIS = "mois", "mois"
        JOUR = "jour", "jour"

    libelle = models.CharField(gettext_lazy("libellé"), max_length=200)
    prix_unitaire = models.DecimalField(gettext_lazy("prix unitaire HT (€)"), max_digits=10, decimal_places=2)
    unite = models.CharField(gettext_lazy("unité"), max_length=12, choices=Unite.choices, default=Unite.FORFAIT)
    recurrent = models.BooleanField(gettext_lazy("récurrent (mensuel)"), default=False)
    actif = models.BooleanField(default=True)

    class Meta:
        ordering = ["libelle"]
        verbose_name_plural = gettext_lazy("catalogue des prestations")

    def __str__(self):
        return f"{self.libelle} ({self.prix_unitaire} € / {self.get_unite_display()})"


class Proposition(models.Model):
    class Statut(models.TextChoices):
        BROUILLON = "brouillon", gettext_lazy("Brouillon")
        ENVOYEE = "envoyee", gettext_lazy("Envoyé")
        ACCEPTEE = "acceptee", gettext_lazy("Accepté")
        REFUSEE = "refusee", gettext_lazy("Refusé")

    opportunite = models.ForeignKey(Opportunite, on_delete=models.CASCADE,
                                    related_name="propositions", verbose_name="affaire")
    numero = models.CharField(gettext_lazy("numéro"), max_length=20, unique=True, blank=True, editable=False)
    version = models.PositiveSmallIntegerField(default=1, editable=False)
    statut = models.CharField(max_length=10, choices=Statut.choices, default=Statut.BROUILLON)
    objet = models.CharField(max_length=200, blank=True)
    validite = models.DateField(gettext_lazy("valable jusqu'au"), null=True, blank=True)
    envoyee_le = models.DateField(gettext_lazy("envoyé le"), null=True, blank=True, editable=False)
    conditions = models.TextField(gettext_lazy("conditions, remarques"), blank=True)
    cree_le = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-cree_le"]
        verbose_name = "devis"
        verbose_name_plural = "devis"

    def __str__(self):
        return f"{self.numero} v{self.version}"

    def save(self, *args, **kwargs):
        if not self.numero:
            annee = timezone.localdate().year
            n = Proposition.objects.filter(numero__startswith=f"P{annee}-").count() + 1
            while Proposition.objects.filter(numero=f"P{annee}-{n:03d}").exists():
                n += 1
            self.numero = f"P{annee}-{n:03d}"
            self.version = self.opportunite.propositions.count() + 1
        if not self.validite:
            self.validite = timezone.localdate() + timedelta(days=30)
        super().save(*args, **kwargs)

    @property
    def total_ponctuel(self):
        return sum((l.total for l in self.lignes.all() if not l.recurrent), Decimal("0"))

    @property
    def total_mensuel(self):
        return sum((l.total for l in self.lignes.all() if l.recurrent), Decimal("0"))

    def marquer(self, statut):
        """Change le statut et déclenche les suites prévues."""
        self.statut = statut
        if statut == self.Statut.ENVOYEE:
            self.envoyee_le = timezone.localdate()
            delai = getattr(settings, "RELANCE_PROPOSITION_JOURS", 10)
            Activite.objects.create(
                type=Activite.Type.APPEL, objet=_("Relancer la proposition %(numero)s") % {"numero": self.numero},
                echeance=timezone.localdate() + timedelta(days=delai),
                client=self.opportunite.client, opportunite=self.opportunite,
                responsable=self.opportunite.responsable)
        self.save()  # le montant de l'affaire suit par synchroniser_affaire


class LigneProposition(models.Model):
    proposition = models.ForeignKey(Proposition, on_delete=models.CASCADE, related_name="lignes")
    prestation = models.ForeignKey(Prestation, on_delete=models.SET_NULL, null=True, blank=True)
    libelle = models.CharField(gettext_lazy("libellé"), max_length=200)
    quantite = models.DecimalField(gettext_lazy("quantité"), max_digits=8, decimal_places=2, default=1)
    prix_unitaire = models.DecimalField(gettext_lazy("prix unitaire HT"), max_digits=10, decimal_places=2)
    recurrent = models.BooleanField("mensuel", default=False)
    remise = models.DecimalField(gettext_lazy("remise (%)"), max_digits=5, decimal_places=2, default=0,
                                 validators=[MinValueValidator(0), MaxValueValidator(100)])

    class Meta:
        ordering = ["id"]
        verbose_name = "ligne"

    def __str__(self):
        return self.libelle

    @property
    def prix_remise(self):
        """Prix unitaire HT après remise."""
        return Decimal(self.prix_unitaire) * (100 - Decimal(self.remise or 0)) / 100

    @property
    def total(self):
        return (Decimal(self.quantite) * self.prix_remise).quantize(Decimal("0.01"))


def synchroniser_affaire(opportunite_id):
    """Remet le montant de l'affaire d'accord avec sa proposition de référence."""
    o = Opportunite.objects.filter(pk=opportunite_id).first()
    if o:
        o.synchroniser_montants()


@receiver([post_save, post_delete], sender=Proposition)
def _proposition_modifiee(sender, instance, **kwargs):
    synchroniser_affaire(instance.opportunite_id)


@receiver([post_save, post_delete], sender=LigneProposition)
def _ligne_modifiee(sender, instance, **kwargs):
    opportunite_id = (Proposition.objects.filter(pk=instance.proposition_id)
                      .values_list("opportunite_id", flat=True).first())
    if opportunite_id:
        synchroniser_affaire(opportunite_id)


class Activite(models.Model):
    class Type(models.TextChoices):
        APPEL = "appel", gettext_lazy("Appel")
        MAIL = "mail", gettext_lazy("Mail")
        RDV = "rdv", gettext_lazy("Rendez-vous")
        TACHE = "tache", gettext_lazy("Tâche")

    type = models.CharField(max_length=6, choices=Type.choices, default=Type.APPEL)
    objet = models.CharField(max_length=200)
    echeance = models.DateField(gettext_lazy("échéance"), default=timezone.localdate)
    fait = models.BooleanField(default=False)
    fait_le = models.DateTimeField(null=True, blank=True, editable=False)
    resultat = models.TextField(gettext_lazy("résultat"), blank=True)
    client = models.ForeignKey(Client, on_delete=models.CASCADE, null=True, blank=True,
                               related_name="activites", verbose_name="client")
    opportunite = models.ForeignKey(Opportunite, on_delete=models.CASCADE, null=True, blank=True,
                                    related_name="activites", verbose_name=gettext_lazy("opportunité"))
    piste = models.ForeignKey(Piste, on_delete=models.CASCADE, null=True, blank=True,
                              related_name="activites")
    responsable = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL,
                                    null=True, blank=True, related_name="activites")
    cree_le = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["fait", "echeance", "id"]
        verbose_name = gettext_lazy("activité")

    def __str__(self):
        return self.objet

    def save(self, *args, **kwargs):
        if self.opportunite_id and not self.client_id:
            self.client = self.opportunite.client
        if self.piste_id and not self.client_id and self.piste.client_id:
            self.client = self.piste.client
        if self.fait and not self.fait_le:
            self.fait_le = timezone.now()
        if not self.fait:
            self.fait_le = None
        super().save(*args, **kwargs)

    @property
    def en_retard(self):
        return not self.fait and self.echeance < timezone.localdate()

    @property
    def cible(self):
        return self.opportunite or self.piste or self.client
