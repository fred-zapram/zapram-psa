"""Données clients de Zapram PSA (lot 1 : le socle).

Un Client est un professionnel ou un particulier, du premier contact
(suspect, prospect) à la fin de la relation (ancien client). Les modules
commercial, support et forfaits viendront s'y rattacher dans les lots suivants.
"""
from decimal import ROUND_HALF_UP, Decimal

from django.conf import settings
from django.core.exceptions import ValidationError
from django.db import IntegrityError, models, transaction
from django.db.models import IntegerField, Max
from django.db.models.functions import Cast, Substr
from django.utils import timezone
from django.utils.text import slugify
from django.utils.translation import gettext as _, gettext_lazy

from langues.nombres import montant

FORMAT_CODE_CLIENT = "CUAAMM-XXXX"


def former_code_client(date, numero):
    """CU + année et mois de création (AAMM) + numéro de client sur 4 chiffres."""
    return f"CU{date:%y%m}-{numero:04d}"


def dernier_numero_client(modele):
    """Plus grand numéro déjà attribué, tous clients confondus (le compteur ne repart jamais à zéro)."""
    return modele.objects.exclude(code_client__isnull=True).exclude(code_client="").aggregate(
        n=Max(Cast(Substr("code_client", 8), IntegerField())))["n"] or 0


def dossier_client(code):
    """Dossier Nextcloud du client, nommé par son code pour ne pas exposer son nom."""
    return f"{settings.NEXTCLOUD_RACINE_CLIENTS}/{code}/"


class Client(models.Model):
    class Type(models.TextChoices):
        PROFESSIONNEL = "pro", gettext_lazy("Professionnel")
        PARTICULIER = "part", gettext_lazy("Particulier")

    class Categorie(models.TextChoices):
        TPE = "tpe", "TPE"
        PME = "pme", "PME"
        ASSOCIATION = "association", gettext_lazy("Association")
        COLLECTIVITE = "collectivite", gettext_lazy("Collectivité")
        PARTICULIER = "particulier", gettext_lazy("Particulier")

    class Statut(models.TextChoices):
        SUSPECT = "suspect", gettext_lazy("Suspect")
        PROSPECT = "prospect", gettext_lazy("Prospect")
        CLIENT = "client", gettext_lazy("Client")
        ANCIEN = "ancien", gettext_lazy("Ancien client")

    class Source(models.TextChoices):
        RECOMMANDATION = "recommandation", gettext_lazy("Recommandation")
        SITE = "site", gettext_lazy("Site web")
        SALON = "salon", gettext_lazy("Salon, événement")
        LINKEDIN = "linkedin", gettext_lazy("LinkedIn")
        APPEL = "appel", gettext_lazy("Appel entrant")
        RESEAU = "reseau", gettext_lazy("Réseau, apporteur")
        AUTRE = "autre", gettext_lazy("Autre")

    type = models.CharField(
        max_length=4, choices=Type.choices, default=Type.PROFESSIONNEL,
        help_text=gettext_lazy("Déduit du type de client : particulier (prix TTC) ou professionnel (prix HT)."))
    categorie = models.CharField(gettext_lazy("type de client"), max_length=12, choices=Categorie.choices, blank=True)
    statut = models.CharField(max_length=10, choices=Statut.choices, default=Statut.PROSPECT)
    nom = models.CharField(
        gettext_lazy("raison sociale ou nom"), max_length=200,
        help_text=gettext_lazy("Raison sociale pour un professionnel, « NOM Prénom » pour un particulier."))
    code_client = models.CharField(
        gettext_lazy("code client"), max_length=12, unique=True, editable=False,
        help_text=gettext_lazy("CUAAMM-XXXX, attribué à la création et jamais modifié : "
                  "année et mois de création, puis numéro de client."))
    code = models.SlugField(
        "sigle", max_length=20, unique=True, blank=True,
        help_text=gettext_lazy("Abréviation interne (ex. CMA). Remplie automatiquement si laissée vide."))
    siren = models.CharField("SIREN", max_length=9, blank=True)
    duns = models.CharField(
        gettext_lazy("numéro D-U-N-S"), max_length=11, blank=True,
        help_text=gettext_lazy("Identifiant Dun & Bradstreet à 9 chiffres, demandé notamment par Apple Business Manager."))
    compte_apple = models.CharField(
        gettext_lazy("n° de compte Apple (SAP)"), max_length=20, blank=True,
        help_text=gettext_lazy("Numéro client Apple (SAP) du client, pour ses achats et Apple Business Manager."))
    reference_externe = models.CharField(
        gettext_lazy("ancien numéro client"), max_length=50, blank=True,
        help_text=gettext_lazy("Numéro du client dans l'outil d'où il a été importé ; sert à repérer les doublons."))
    secteur = models.CharField(gettext_lazy("secteur d'activité"), max_length=100, blank=True)
    effectif = models.PositiveIntegerField(null=True, blank=True)
    email = models.EmailField(gettext_lazy("e-mail principal"), blank=True)
    telephone = models.CharField(gettext_lazy("téléphone"), max_length=30, blank=True)
    source = models.CharField(max_length=20, choices=Source.choices, blank=True)
    apporteur = models.CharField(max_length=100, blank=True)
    responsable = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True,
        related_name="clients_suivis", verbose_name=gettext_lazy("responsable du compte"))
    dossier_nextcloud = models.CharField(
        gettext_lazy("dossier Nextcloud"), max_length=300, blank=True,
        help_text=gettext_lazy("Chemin du dossier client, nommé par le code client."))
    notes = models.TextField(blank=True)
    note_privee = models.TextField(
        gettext_lazy("note privée"), blank=True,
        help_text=gettext_lazy("Réservée à votre équipe : jamais reprise dans la Documentation permanente."))
    # Les 2 ou 3 interlocuteurs à garder sous les yeux sur la vue d'ensemble de la fiche ;
    # les autres contacts sont dans l'onglet Contacts.
    contacts_cles = models.ManyToManyField("Contact", blank=True, related_name="cle_chez",
                                           verbose_name=gettext_lazy("contacts clés"))
    # Interlocuteurs de la relation contractuelle (signature, renouvellement) et de la facturation.
    contacts_contrat = models.ManyToManyField("Contact", blank=True, related_name="contrat_chez",
                                              verbose_name=gettext_lazy("contacts contrat"))
    contacts_facturation = models.ManyToManyField("Contact", blank=True, related_name="facturation_chez",
                                                  verbose_name=gettext_lazy("contacts facturation"))
    cree_le = models.DateTimeField(gettext_lazy("créé le"), auto_now_add=True)
    modifie_le = models.DateTimeField(gettext_lazy("modifié le"), auto_now=True)

    class Meta:
        ordering = ["nom"]

    def __str__(self):
        return self.nom

    @property
    def est_particulier(self):
        return self.type == self.Type.PARTICULIER

    def _type_depuis_categorie(self):
        """Particulier ou professionnel (HT/TTC, SIREN) suit le type de client choisi."""
        if self.categorie == self.Categorie.PARTICULIER:
            self.type = self.Type.PARTICULIER
        elif self.categorie:
            self.type = self.Type.PROFESSIONNEL

    def clean(self):
        self._type_depuis_categorie()
        self.duns = "".join(c for c in self.duns if c.isdigit()) if self.duns else ""
        if self.duns and len(self.duns) != 9:
            raise ValidationError({"duns": _("Le numéro D-U-N-S compte 9 chiffres.")})
        self.compte_apple = self.compte_apple.strip()
        if self.siren and (not self.siren.isdigit() or len(self.siren) != 9):
            raise ValidationError({"siren": _("Le SIREN compte 9 chiffres.")})
        if self.siren and self.est_particulier:
            raise ValidationError({"siren": _("Un particulier n'a pas de SIREN.")})

    def save(self, *args, **kwargs):
        self._type_depuis_categorie()
        if not self.code:
            base = slugify(self.nom)[:16].upper() or "CLIENT"
            code, n = base, 2
            while Client.objects.filter(code=code).exclude(pk=self.pk).exists():
                code, n = f"{base[:14]}-{n}", n + 1
            self.code = code
        if self.code_client:
            if not self.dossier_nextcloud:
                self.dossier_nextcloud = dossier_client(self.code_client)
            return super().save(*args, **kwargs)
        # Nouveau client : numéro suivant. Deux créations simultanées peuvent viser le
        # même numéro ; la contrainte d'unicité tranche et la perdante reprend le suivant.
        for essai in range(5):
            self.code_client = former_code_client(timezone.localdate(), dernier_numero_client(Client) + 1)
            dossier_auto = not self.dossier_nextcloud
            if dossier_auto:
                self.dossier_nextcloud = dossier_client(self.code_client)
            try:
                with transaction.atomic():
                    return super().save(*args, **kwargs)
            except IntegrityError:
                if not Client.objects.filter(code_client=self.code_client).exclude(pk=self.pk).exists():
                    raise
                self.code_client = ""
                if dossier_auto:
                    self.dossier_nextcloud = ""
        raise IntegrityError(_("Impossible d'attribuer un code client unique."))


class TrancheDeplacement(models.Model):
    """Grille des frais de déplacement, distance ALLER-RETOUR depuis le point de départ de la société
    (settings.DEPLACEMENT_DEPART). Vide à l'installation : tout déplacement est alors « sur devis ».

    Le prix s'entend HT pour un professionnel et TTC pour un particulier.
    Une tranche sans prix signifie « sur devis ».
    """
    jusqu_a_km = models.PositiveIntegerField(
        gettext_lazy("jusqu'à (km aller-retour, exclu)"), null=True, blank=True, unique=True,
        help_text=gettext_lazy("Laisser vide pour la dernière tranche (au-delà)."))
    prix = models.DecimalField(
        max_digits=7, decimal_places=2, null=True, blank=True,
        help_text=gettext_lazy("Vide = sur devis."))

    class Meta:
        ordering = [models.F("jusqu_a_km").asc(nulls_last=True)]
        verbose_name = gettext_lazy("tranche de déplacement")
        verbose_name_plural = gettext_lazy("grille des déplacements")

    def __str__(self):
        borne = _("moins de %(jusqu_a_km)s km A/R") % {"jusqu_a_km": self.jusqu_a_km} if self.jusqu_a_km else _("au-delà")
        prix = _("sur devis") if self.prix is None else montant(self.prix, 2)
        return f"{borne} : {prix}"


GRILLE_EXEMPLE = [(5, Decimal("0")), (20, Decimal("15")), (35, Decimal("30")), (50, Decimal("50")), (None, None)]


def creer_grille_exemple():
    """Grille d'exemple (données de démonstration, tests) : ne remplace jamais une grille existante."""
    if not TrancheDeplacement.objects.exists():
        TrancheDeplacement.objects.bulk_create(
            TrancheDeplacement(jusqu_a_km=km, prix=prix) for km, prix in GRILLE_EXEMPLE)


def majoration_montagne():
    """Majoration des déplacements en montagne, en fraction (0.30 pour 30 %)."""
    return Decimal(str(settings.DEPLACEMENT_MAJORATION_MONTAGNE)) / 100


def prix_deplacement(distance_ar_km, montagne=False, peage_ar=Decimal("0")):
    """Prix d'un déplacement, ou None si sur devis.

    Ordre : tranche de la grille selon la distance aller-retour, majoration en
    montagne (DEPLACEMENT_MAJORATION_MONTAGNE), puis + le péage aller-retour réel.
    """
    distance = Decimal(str(distance_ar_km))
    tranche = None
    for t in TrancheDeplacement.objects.all():
        if t.jusqu_a_km is None or distance < t.jusqu_a_km:
            tranche = t
            break
    if tranche is None or tranche.prix is None:
        return None
    prix = tranche.prix
    if montagne:
        prix = prix * (1 + majoration_montagne())
    prix += Decimal(peage_ar or 0)
    return prix.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)


class Site(models.Model):
    client = models.ForeignKey(Client, on_delete=models.CASCADE, related_name="sites")
    nom = models.CharField(max_length=100, default="Principal")
    adresse = models.CharField(max_length=200, blank=True)
    code_postal = models.CharField(max_length=10, blank=True)
    commune = models.CharField(max_length=100, blank=True)
    notes_acces = models.TextField(gettext_lazy("notes d'accès"), blank=True)
    distance_ar_km = models.DecimalField(
        gettext_lazy("distance aller-retour (km)"), max_digits=6, decimal_places=1, null=True, blank=True,
        help_text=gettext_lazy("Par la route, depuis le point de départ de vos déplacements."))
    peage_ar = models.DecimalField(gettext_lazy("péage aller-retour (€)"), max_digits=6, decimal_places=2, default=0)
    montagne = models.BooleanField(gettext_lazy("localité en montagne"), default=False, help_text=gettext_lazy("Majoration du déplacement."))

    class Meta:
        ordering = ["client", "nom"]

    def __str__(self):
        return f"{self.client.code_client} · {self.nom}"

    def prix_deplacement(self):
        if self.distance_ar_km is None:
            return None
        return prix_deplacement(self.distance_ar_km, self.montagne, self.peage_ar)


class Contact(models.Model):
    clients = models.ManyToManyField(Client, related_name="contacts", blank=True)
    prenom = models.CharField(gettext_lazy("prénom"), max_length=100, blank=True)
    nom = models.CharField(max_length=100)
    role = models.CharField(gettext_lazy("rôle"), max_length=100, blank=True)
    email = models.EmailField("e-mail", blank=True)
    telephone = models.CharField(gettext_lazy("téléphone"), max_length=30, blank=True)
    mobile = models.CharField(max_length=30, blank=True)
    # Lien avec la fiche iCloud (lot 6) : renseigné par la synchronisation CardDAV.
    vcard_uid = models.CharField(gettext_lazy("UID vCard"), max_length=200, blank=True, editable=False)
    vcard_href = models.CharField(max_length=300, blank=True, editable=False)
    vcard_etag = models.CharField(max_length=100, blank=True, editable=False)
    # Départ constaté dans l'annuaire du client (Entra ID, Google Workspace, SCIM, Active Directory) :
    # le contact est gardé (historique des tickets) mais marqué parti, et son accès au portail coupé.
    parti_le = models.DateTimeField(
        gettext_lazy("parti le"), null=True, blank=True,
        help_text=gettext_lazy("Renseigné quand la personne a quitté l'entreprise (annuaire du client ou à la main)."))

    class Meta:
        ordering = ["nom", "prenom"]

    def __str__(self):
        return f"{self.prenom} {self.nom}".strip()

    @property
    def parti(self):
        return self.parti_le is not None

    @property
    def synchronise(self):
        """Tenu à jour par l'annuaire d'un client (badge « synchronisé »)."""
        membres = getattr(self, "membres_annuaire", None)
        return bool(membres is not None and membres.filter(actif=True).exists())


class Contrat(models.Model):
    class Type(models.TextChoices):
        MAINTENANCE = "maintenance", gettext_lazy("Maintenance")
        FORFAIT = "forfait", gettext_lazy("Forfait de prestation")
        REGIE = "regie", gettext_lazy("Régie")
        HEURES = "heures", gettext_lazy("Forfait d'heures prépayé")

    client = models.ForeignKey(Client, on_delete=models.CASCADE, related_name="contrats")
    type = models.CharField(max_length=12, choices=Type.choices)
    intitule = models.CharField(gettext_lazy("intitulé"), max_length=200, blank=True)
    debut = models.DateField(gettext_lazy("début"))
    fin = models.DateField(null=True, blank=True)
    heures_incluses = models.DecimalField(gettext_lazy("heures incluses"), max_digits=6, decimal_places=2, default=0)
    montant_ht = models.DecimalField(gettext_lazy("montant HT"), max_digits=10, decimal_places=2, null=True, blank=True)
    # Facturation des tickets rattachés au contrat (voir facturation/tickets.py)
    taux_horaire_ht = models.DecimalField(
        gettext_lazy("taux horaire HT"), max_digits=8, decimal_places=2, null=True, blank=True,
        help_text=gettext_lazy("Régie, ou dépassement d'un forfait d'heures. Vide : tarif du catalogue."))

    class Meta:
        ordering = ["-debut"]

    def __str__(self):
        return f"{self.get_type_display()} · {self.client} ({self.debut:%d/%m/%Y})"

    def clean(self):
        if self.fin and self.fin < self.debut:
            raise ValidationError({"fin": _("La fin précède le début.")})

    def en_cours(self, jour=None):
        jour = jour or timezone.localdate()
        return self.debut <= jour and (self.fin is None or self.fin >= jour)

    @property
    def couvre_le_temps(self):
        """Le temps des tickets est payé par le contrat (forfait d'heures, maintenance, forfait de prestation).
        En régie, il se facture au mois."""
        return self.type != self.Type.REGIE


class Note(models.Model):
    class Type(models.TextChoices):
        APPEL = "appel", gettext_lazy("Appel")
        MAIL = "mail", gettext_lazy("Mail")
        VISITE = "visite", gettext_lazy("Visite")
        DECISION = "decision", gettext_lazy("Décision")
        AUTRE = "autre", gettext_lazy("Autre")

    client = models.ForeignKey(Client, on_delete=models.CASCADE, related_name="historique")
    date = models.DateField()
    type = models.CharField(max_length=10, choices=Type.choices, default=Type.APPEL)
    texte = models.TextField()
    auteur = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True, editable=False)

    class Meta:
        ordering = ["-date", "-id"]
        verbose_name = "note"
        verbose_name_plural = "historique"


# --- Domaines mail des clients -------------------------------------------------------

# Messageries grand public : une adresse @gmail.com ne dit rien de l'entreprise.
# Jamais rattachées à un client, ni pour les demandes sans connexion ni pour l'inscription.
DOMAINES_PUBLICS = frozenset("""
gmail.com googlemail.com outlook.com outlook.fr hotmail.com hotmail.fr live.com live.fr msn.com
yahoo.com yahoo.fr ymail.com icloud.com me.com mac.com aol.com aol.fr gmx.com gmx.fr gmx.de
orange.fr wanadoo.fr free.fr sfr.fr neuf.fr club-internet.fr bbox.fr numericable.fr laposte.net
proton.me protonmail.com pm.me tutanota.com zoho.com mail.com yandex.com ik.me infomaniak.com
""".split())


def domaine_de(email):
    """« Sophie@Duval.fr » → « duval.fr » ; chaîne vide si l'adresse n'en est pas une."""
    _debut, arobase, domaine = (email or "").strip().rpartition("@")
    return domaine.lower().strip(".") if arobase else ""


def normaliser_domaine(texte):
    """« https://www.Duval.fr/ », « @duval.fr » ou « duval.fr » → « duval.fr »."""
    d = (texte or "").strip().lower()
    for prefixe in ("https://", "http://", "@", "www."):
        d = d.removeprefix(prefixe)
    return d.split("/")[0].strip(".")


class DomaineMail(models.Model):
    """Domaine des adresses mail d'un client (ex. duval.fr pour CU2701-0004).

    Sert au portail support : rattacher une demande déposée sans connexion,
    autoriser l'inscription en autonomie des collaborateurs du client, et ranger leurs
    comptes Authentik dans le groupe du client (nommé par son code client).
    """
    FORMAT = r"^(?=.{4,253}$)([a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?\.)+[a-z]{2,63}$"

    client = models.ForeignKey(Client, on_delete=models.CASCADE, related_name="domaines_mail")
    domaine = models.CharField(max_length=253, unique=True)
    inscription = models.BooleanField(
        gettext_lazy("inscription libre au portail"), default=True,
        help_text=gettext_lazy("Toute personne qui a une adresse de ce domaine peut créer son compte sur le portail "
                  "(rôle utilisateur : elle ne voit que ses propres demandes)."))

    class Meta:
        ordering = ["domaine"]
        verbose_name = gettext_lazy("domaine mail")
        verbose_name_plural = gettext_lazy("domaines mail")

    def __str__(self):
        return self.domaine

    def clean(self):
        import re
        self.domaine = normaliser_domaine(self.domaine)
        if not re.match(self.FORMAT, self.domaine):
            raise ValidationError({"domaine": _("« %(domaine)s » n'est pas un nom de domaine.") % {"domaine": self.domaine}})
        if self.domaine in DOMAINES_PUBLICS:
            raise ValidationError({"domaine": _("%(domaine)s est une messagerie grand public : elle ne peut pas désigner un client.") % {"domaine": self.domaine}})
        if self.domaine == domaine_de(settings.SUPPORT_EMAIL):
            from config.theme import societe_nom
            raise ValidationError({"domaine": _("Le domaine de %(PSA_SOCIETE_NOM)s ne peut pas désigner un client.") % {"PSA_SOCIETE_NOM": societe_nom()}})

    @classmethod
    def client_pour(cls, email):
        """Le client dont le domaine correspond à l'adresse, ou None."""
        d = domaine_de(email)
        if not d or d in DOMAINES_PUBLICS:
            return None
        trouve = cls.objects.filter(domaine=d).select_related("client").first()
        return trouve.client if trouve else None
