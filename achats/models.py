"""Achats et stock (option d'installation « achats_stock »).

- Fournisseurs, avec leurs références et prix d'achat par article, dans leur devise.
- Commandes fournisseurs : chaque ligne peut servir plusieurs lignes de bons de commande
  clients (un seul achat chez le grossiste pour trois clients).
- Réceptions : ce qui arrive entre en stock dans un entrepôt, avec ses numéros de série.
- Bons de livraison : ce qui part chez le client sort du stock.
- Le stock est la somme des mouvements ; rien n'est stocké en double.

Les prix d'achat sont saisis dans la devise du fournisseur ; le taux de change de la commande
donne la valeur dans la devise principale de l'installation (langues/devises.py), qui sert au coût
moyen pondéré du stock.
"""
import re
from decimal import Decimal

from django.conf import settings
from django.core.exceptions import ValidationError
from django.db import IntegrityError, models, transaction
from django.db.models import Sum
from django.utils import timezone

from catalogue.models import Article
from clients.models import Client, Site
from commandes.models import BonCommande, LigneBonCommande
from langues.devises import devise_principale

CENTIME = Decimal("0.01")


class Devise(models.TextChoices):
    EUR = "EUR", "EUR (€)"
    USD = "USD", "USD ($)"
    GBP = "GBP", "GBP (£)"
    CHF = "CHF", "CHF"
    CAD = "CAD", "CAD (CA$)"


def numeroter(objet, prefixe):
    """Attribue PREFIXE2026-001 puis enregistre (même règle que les bons de commande)."""
    modele = type(objet)
    annee = timezone.localdate().year
    for _ in range(5):
        n = modele.objects.filter(numero__startswith=f"{prefixe}{annee}-").count() + 1
        while modele.objects.filter(numero=f"{prefixe}{annee}-{n:03d}").exists():
            n += 1
        objet.numero = f"{prefixe}{annee}-{n:03d}"
        try:
            with transaction.atomic():
                return models.Model.save(objet)
        except IntegrityError:
            if not modele.objects.filter(numero=objet.numero).exclude(pk=objet.pk).exists():
                raise
            objet.numero = ""
    raise IntegrityError(f"Impossible d'attribuer un numéro {prefixe} unique.")


def lire_series(texte):
    """Numéros de série saisis un par ligne (ou séparés par virgules / points-virgules)."""
    vus, series = set(), []
    for s in re.split(r"[\n,;]+", texte or ""):
        s = s.strip()
        if s and s.upper() not in vus:
            vus.add(s.upper())
            series.append(s)
    return series


# --- Référentiel --------------------------------------------------------------------------

class Fournisseur(models.Model):
    nom = models.CharField(max_length=200, unique=True)
    siren = models.CharField("SIREN", max_length=9, blank=True, db_index=True)
    tva_intracom = models.CharField("n° de TVA intracommunautaire", max_length=20, blank=True)
    email = models.EmailField("e-mail des commandes", blank=True)
    telephone = models.CharField("téléphone", max_length=30, blank=True)
    site_web = models.URLField("site web", blank=True)
    adresse = models.TextField(blank=True)
    devise = models.CharField(max_length=3, choices=Devise.choices, default=devise_principale,
                              help_text="Devise des prix d'achat et des commandes.")
    numero_client = models.CharField("notre n° de client", max_length=60, blank=True)
    delai_jours = models.PositiveSmallIntegerField("délai de livraison (jours)", null=True, blank=True)
    notes = models.TextField(blank=True)
    actif = models.BooleanField(default=True)
    cree_le = models.DateTimeField("créé le", auto_now_add=True)

    class Meta:
        ordering = ["nom"]
        verbose_name = "fournisseur"

    def __str__(self):
        return self.nom

    def clean(self):
        if self.siren and not re.fullmatch(r"\d{9}", self.siren):
            raise ValidationError({"siren": "Le SIREN compte 9 chiffres."})


class ArticleFournisseur(models.Model):
    """Référence et prix d'achat d'un article chez un fournisseur (plusieurs fournisseurs par article)."""
    article = models.ForeignKey(Article, on_delete=models.CASCADE, related_name="tarifs_fournisseurs")
    fournisseur = models.ForeignKey(Fournisseur, on_delete=models.CASCADE, related_name="tarifs")
    reference = models.CharField("référence fournisseur", max_length=80, blank=True)
    prix_achat = models.DecimalField("prix d'achat HT", max_digits=12, decimal_places=2)
    devise = models.CharField(max_length=3, choices=Devise.choices, default=devise_principale)
    principal = models.BooleanField("fournisseur habituel", default=False)
    mis_a_jour_le = models.DateField("prix du", default=timezone.localdate)

    class Meta:
        ordering = ["-principal", "prix_achat"]
        verbose_name = "prix fournisseur"
        verbose_name_plural = "prix fournisseurs"
        constraints = [models.UniqueConstraint(fields=["article", "fournisseur"],
                                               name="achats_un_prix_par_fournisseur")]

    def __str__(self):
        return f"{self.article} · {self.fournisseur} : {self.prix_achat} {self.devise}"


class Entrepot(models.Model):
    nom = models.CharField(max_length=100, unique=True)
    adresse = models.TextField(blank=True)
    defaut = models.BooleanField("entrepôt par défaut", default=False,
                                 help_text="Proposé pour les réceptions et les livraisons.")
    actif = models.BooleanField(default=True)

    class Meta:
        ordering = ["-defaut", "nom"]
        verbose_name = "entrepôt"

    def __str__(self):
        return self.nom

    def save(self, *args, **kwargs):
        with transaction.atomic():
            super().save(*args, **kwargs)
            if self.defaut:
                Entrepot.objects.exclude(pk=self.pk).filter(defaut=True).update(defaut=False)

    @classmethod
    def par_defaut(cls):
        e = cls.objects.filter(actif=True).first()
        if e is None:
            e = cls.objects.create(nom="Stock principal", defaut=True)
        return e


class ReglageStock(models.Model):
    """Ce que le stock doit savoir d'un article : suivi des séries, seuil d'alerte."""
    article = models.OneToOneField(Article, on_delete=models.CASCADE, related_name="reglage_stock")
    suivi_serie = models.BooleanField("suivi par numéro de série", default=False,
                                      help_text="Chaque pièce reçue ou livrée porte son numéro.")
    stock_minimum = models.DecimalField("stock minimum", max_digits=10, decimal_places=2, default=0,
                                        help_text="En dessous, l'article est signalé à réapprovisionner.")
    emplacement = models.CharField(max_length=60, blank=True, help_text="Étagère, bac…")

    class Meta:
        verbose_name = "réglage de stock"

    def __str__(self):
        return f"Stock · {self.article}"


def suivi_serie(article):
    r = getattr(article, "reglage_stock", None) if article else None
    return bool(r and r.suivi_serie)


# --- Commandes fournisseurs ----------------------------------------------------------------

class CommandeFournisseur(models.Model):
    class Statut(models.TextChoices):
        BROUILLON = "brouillon", "Brouillon"
        ENVOYEE = "envoyee", "Commandée"
        PARTIELLE = "partielle", "Reçue en partie"
        RECUE = "recue", "Reçue"
        ANNULEE = "annulee", "Annulée"

    TONS = {"brouillon": "neutre", "envoyee": "info", "partielle": "attention", "recue": "ok",
            "annulee": "alerte"}

    numero = models.CharField("numéro", max_length=20, unique=True, blank=True, editable=False)
    fournisseur = models.ForeignKey(Fournisseur, on_delete=models.PROTECT, related_name="commandes")
    statut = models.CharField(max_length=10, choices=Statut.choices, default=Statut.BROUILLON)
    reference_fournisseur = models.CharField("n° de commande chez le fournisseur", max_length=60, blank=True)
    devise = models.CharField(max_length=3, choices=Devise.choices, default=devise_principale)
    taux_change = models.DecimalField(
        "taux de change", max_digits=12, decimal_places=6, default=Decimal("1"),
        help_text="Valeur dans la devise principale d'une unité de la devise de la commande "
                  "(principale en euros : 1 USD = 0,92 € → 0,92).")
    entrepot = models.ForeignKey(Entrepot, on_delete=models.PROTECT, null=True, blank=True,
                                 related_name="commandes", verbose_name="livrée à l'entrepôt")
    commandee_le = models.DateField("commandée le", null=True, blank=True)
    livraison_prevue = models.DateField("livraison prévue le", null=True, blank=True)
    frais_port = models.DecimalField("frais de port HT", max_digits=10, decimal_places=2, default=0)
    notes = models.TextField("notes internes", blank=True)
    responsable = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True,
                                    blank=True, related_name="commandes_fournisseurs")
    cree_le = models.DateTimeField("créée le", auto_now_add=True)
    modifie_le = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["-cree_le"]
        verbose_name = "commande fournisseur"
        verbose_name_plural = "commandes fournisseurs"

    def __str__(self):
        return self.numero or "Commande fournisseur"

    def save(self, *args, **kwargs):
        if self.numero:
            return super().save(*args, **kwargs)
        return numeroter(self, "CF")

    @property
    def ton(self):
        return self.TONS.get(self.statut, "neutre")

    @property
    def modifiable(self):
        return self.statut == self.Statut.BROUILLON

    @property
    def a_recevoir(self):
        return self.statut in (self.Statut.ENVOYEE, self.Statut.PARTIELLE)

    @property
    def total(self):
        return sum((l.total for l in self.lignes.all()), Decimal("0")) + self.frais_port

    @property
    def en_devise_principale(self):
        return self.devise == devise_principale()

    @property
    def total_principal(self):
        """Total ramené à la devise principale par le taux de la commande."""
        return (self.total * self.taux_change).quantize(CENTIME)

    def bons_commande(self):
        return (BonCommande.objects.filter(lignes__lignes_achat__commande=self)
                .select_related("client").distinct())

    def envoyer(self, reference=""):
        """Commande passée : les lignes clients servies passent en « Commandé »."""
        if not self.modifiable:
            raise ValidationError("Seule une commande en brouillon peut être passée.")
        if not self.lignes.exists():
            raise ValidationError("La commande n'a aucune ligne.")
        with transaction.atomic():
            self.statut = self.Statut.ENVOYEE
            self.commandee_le = self.commandee_le or timezone.localdate()
            if reference:
                self.reference_fournisseur = reference
            self.save()
            for ligne in self.lignes.all():
                for lbc in ligne.lignes_client.all():
                    if lbc.approvisionnement in (LigneBonCommande.Appro.A_COMMANDER,
                                                 LigneBonCommande.Appro.NON_REQUIS):
                        lbc.approvisionnement = LigneBonCommande.Appro.COMMANDE
                    lbc.fournisseur = self.fournisseur.nom[:100]
                    lbc.commande_fournisseur = (self.reference_fournisseur or self.numero)[:60]
                    lbc.commande_le = self.commandee_le
                    lbc.save(update_fields=["approvisionnement", "fournisseur", "commande_fournisseur",
                                            "commande_le"])
            for bc in self.bons_commande():
                bc.avancer()

    def annuler(self):
        if self.statut in (self.Statut.PARTIELLE, self.Statut.RECUE):
            raise ValidationError("Une commande déjà reçue, même en partie, ne s'annule pas.")
        with transaction.atomic():
            deja_passee = self.statut == self.Statut.ENVOYEE
            self.statut = self.Statut.ANNULEE
            self.save(update_fields=["statut", "modifie_le"])
            if deja_passee:
                for ligne in self.lignes.all():
                    ligne.lignes_client.filter(approvisionnement=LigneBonCommande.Appro.COMMANDE).update(
                        approvisionnement=LigneBonCommande.Appro.A_COMMANDER, commande_fournisseur="",
                        commande_le=None)

    def mettre_a_jour_statut(self):
        lignes = list(self.lignes.all())
        if not lignes or self.statut in (self.Statut.BROUILLON, self.Statut.ANNULEE):
            return
        if all(l.reste <= 0 for l in lignes):
            self.statut = self.Statut.RECUE
        elif any(l.quantite_recue > 0 for l in lignes):
            self.statut = self.Statut.PARTIELLE
        self.save(update_fields=["statut", "modifie_le"])

    @classmethod
    def depuis_besoins(cls, fournisseur, lignes_bc, utilisateur=None):
        """Brouillon qui regroupe des lignes « à commander » de plusieurs bons de commande.

        Les lignes d'un même article (ou de même libellé) sont additionnées en une ligne d'achat
        reliée à toutes les lignes clients qu'elle sert.
        """
        lignes_bc = list(lignes_bc)
        if not lignes_bc:
            raise ValidationError("Aucune ligne à commander.")
        with transaction.atomic():
            cf = cls.objects.create(fournisseur=fournisseur, devise=fournisseur.devise,
                                    responsable=utilisateur, entrepot=Entrepot.par_defaut())
            groupes = {}
            for lbc in lignes_bc:
                cle = ("a", lbc.article_id) if lbc.article_id else ("l", lbc.libelle.strip().lower())
                groupes.setdefault(cle, []).append(lbc)
            for groupe in groupes.values():
                premiere = groupe[0]
                tarif = None
                if premiere.article_id:
                    tarif = ArticleFournisseur.objects.filter(article_id=premiere.article_id,
                                                              fournisseur=fournisseur).first()
                if tarif:
                    prix, reference = tarif.prix_achat, tarif.reference
                else:
                    prix = (premiere.article.prix_achat_ht if premiere.article else None) or Decimal("0")
                    reference = premiere.reference_fournisseur
                ligne = LigneCommandeFournisseur.objects.create(
                    commande=cf, article=premiere.article, libelle=premiere.libelle[:200],
                    reference=reference[:80], prix_unitaire=prix,
                    quantite=sum((l.quantite for l in groupe), Decimal("0")))
                ligne.lignes_client.set(groupe)
        return cf


class LigneCommandeFournisseur(models.Model):
    commande = models.ForeignKey(CommandeFournisseur, on_delete=models.CASCADE, related_name="lignes")
    article = models.ForeignKey(Article, on_delete=models.PROTECT, null=True, blank=True,
                                related_name="lignes_achat", verbose_name="article du catalogue")
    libelle = models.CharField("libellé", max_length=200)
    reference = models.CharField("référence fournisseur", max_length=80, blank=True)
    quantite = models.DecimalField("quantité", max_digits=10, decimal_places=2, default=1)
    prix_unitaire = models.DecimalField("prix unitaire HT", max_digits=12, decimal_places=2, default=0,
                                        help_text="Dans la devise de la commande.")
    lignes_client = models.ManyToManyField(LigneBonCommande, blank=True, related_name="lignes_achat",
                                           verbose_name="lignes de bons de commande servies")

    class Meta:
        ordering = ["id"]
        verbose_name = "ligne de commande fournisseur"

    def __str__(self):
        return self.libelle

    @property
    def total(self):
        return (self.quantite * self.prix_unitaire).quantize(CENTIME)

    @property
    def cout_unitaire_principal(self):
        return (self.prix_unitaire * self.commande.taux_change).quantize(Decimal("0.0001"))

    @property
    def quantite_recue(self):
        return self.receptions.aggregate(q=Sum("quantite"))["q"] or Decimal("0")

    @property
    def reste(self):
        return self.quantite - self.quantite_recue


# --- Réceptions --------------------------------------------------------------------------------

class Reception(models.Model):
    commande = models.ForeignKey(CommandeFournisseur, on_delete=models.PROTECT, related_name="receptions")
    entrepot = models.ForeignKey(Entrepot, on_delete=models.PROTECT, related_name="receptions")
    recue_le = models.DateField("reçue le", default=timezone.localdate)
    bon_livraison_fournisseur = models.CharField("n° du bon de livraison fournisseur", max_length=60, blank=True)
    notes = models.TextField(blank=True)
    par = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True,
                            related_name="+")
    cree_le = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-recue_le", "-id"]
        verbose_name = "réception"

    def __str__(self):
        return f"Réception {self.commande} du {self.recue_le:%d/%m/%Y}"


class LigneReception(models.Model):
    reception = models.ForeignKey(Reception, on_delete=models.CASCADE, related_name="lignes")
    ligne_commande = models.ForeignKey(LigneCommandeFournisseur, on_delete=models.PROTECT,
                                       related_name="receptions")
    quantite = models.DecimalField("quantité reçue", max_digits=10, decimal_places=2)

    class Meta:
        ordering = ["id"]


def receptionner(commande, quantites, *, entrepot, series=None, recue_le=None, bon_livraison="",
                 notes="", par=None):
    """Enregistre une réception : {ligne_pk: quantité}, {ligne_pk: [séries]}.

    Les articles du catalogue entrent en stock (avec leur coût en euros), leurs numéros de série
    sont créés ; quand une ligne d'achat est complète, les lignes clients servies passent « Reçu ».
    """
    series = series or {}
    if not commande.a_recevoir:
        raise ValidationError("Cette commande n'attend pas de réception.")
    lignes = {l.pk: l for l in commande.lignes.select_related("article", "article__reglage_stock")}
    a_traiter = []
    for pk, q in quantites.items():
        q = Decimal(q or 0)
        if q <= 0:
            continue
        ligne = lignes.get(int(pk))
        if ligne is None:
            raise ValidationError("Ligne inconnue.")
        if q > ligne.reste:
            raise ValidationError(f"« {ligne.libelle} » : {q:g} reçus pour {ligne.reste:g} attendus.")
        s = series.get(pk) or series.get(int(pk)) or []
        if suivi_serie(ligne.article) and len(s) != q:
            raise ValidationError(f"« {ligne.libelle} » : {q:g} pièce(s) reçue(s), {len(s)} n° de série saisi(s).")
        if s and len(s) != q:
            raise ValidationError(f"« {ligne.libelle} » : autant de n° de série que de pièces, ou aucun.")
        if s and ligne.article is None:
            raise ValidationError(f"« {ligne.libelle} » : les n° de série demandent un article du catalogue.")
        if s and q != int(q):
            raise ValidationError(f"« {ligne.libelle} » : quantité entière attendue avec des n° de série.")
        if ligne.article:
            deja = NumeroSerie.objects.filter(article=ligne.article, numero__in=s).values_list("numero", flat=True)
            if deja:
                raise ValidationError(f"N° de série déjà connus : {', '.join(deja)}.")
        a_traiter.append((ligne, q, s))
    if not a_traiter:
        raise ValidationError("Aucune quantité reçue.")
    with transaction.atomic():
        reception = Reception.objects.create(
            commande=commande, entrepot=entrepot, recue_le=recue_le or timezone.localdate(),
            bon_livraison_fournisseur=bon_livraison, notes=notes, par=par)
        for ligne, q, s in a_traiter:
            lr = LigneReception.objects.create(reception=reception, ligne_commande=ligne, quantite=q)
            if ligne.article and ligne.article.type == Article.Type.PRODUIT:
                MouvementStock.objects.create(
                    article=ligne.article, entrepot=entrepot, quantite=q, type=MouvementStock.Type.RECEPTION,
                    cout_unitaire=ligne.cout_unitaire_principal, ligne_reception=lr, par=par,
                    date=reception.recue_le, libelle=f"Réception {commande.numero}")
            for numero in s:
                NumeroSerie.objects.create(article=ligne.article, numero=numero, entrepot=entrepot,
                                           ligne_reception=lr)
            if ligne.reste <= 0:
                ligne.lignes_client.exclude(approvisionnement=LigneBonCommande.Appro.NON_REQUIS).update(
                    approvisionnement=LigneBonCommande.Appro.RECU)
        commande.mettre_a_jour_statut()
    return reception


# --- Stock ------------------------------------------------------------------------------------

class MouvementStock(models.Model):
    class Type(models.TextChoices):
        RECEPTION = "reception", "Réception fournisseur"
        LIVRAISON = "livraison", "Livraison client"
        TRANSFERT = "transfert", "Transfert entre entrepôts"
        AJUSTEMENT = "ajustement", "Ajustement d'inventaire"

    article = models.ForeignKey(Article, on_delete=models.PROTECT, related_name="mouvements_stock")
    entrepot = models.ForeignKey(Entrepot, on_delete=models.PROTECT, related_name="mouvements")
    quantite = models.DecimalField("quantité", max_digits=10, decimal_places=2,
                                   help_text="Positive à l'entrée, négative à la sortie.")
    type = models.CharField(max_length=10, choices=Type.choices)
    date = models.DateField(default=timezone.localdate)
    cout_unitaire = models.DecimalField("coût unitaire", max_digits=12, decimal_places=4,
                                        null=True, blank=True, help_text="Dans la devise principale.")
    libelle = models.CharField("libellé", max_length=200, blank=True)
    ligne_reception = models.ForeignKey(LigneReception, on_delete=models.CASCADE, null=True, blank=True,
                                        related_name="mouvements")
    ligne_livraison = models.ForeignKey("LigneLivraison", on_delete=models.CASCADE, null=True, blank=True,
                                        related_name="mouvements")
    par = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True,
                            related_name="+")
    cree_le = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-date", "-id"]
        verbose_name = "mouvement de stock"
        verbose_name_plural = "mouvements de stock"
        indexes = [models.Index(fields=["article", "entrepot"])]

    def __str__(self):
        return f"{self.article} {self.quantite:+g} ({self.entrepot})"


def quantite_en_stock(article, entrepot=None):
    qs = MouvementStock.objects.filter(article=article)
    if entrepot is not None:
        qs = qs.filter(entrepot=entrepot)
    return qs.aggregate(q=Sum("quantite"))["q"] or Decimal("0")


def cout_moyen(article):
    """Coût moyen pondéré des entrées valorisées (réceptions, ajustements avec coût), dans la devise
    principale."""
    total_q, total_v = Decimal("0"), Decimal("0")
    for q, c in (MouvementStock.objects.filter(article=article, quantite__gt=0, cout_unitaire__isnull=False)
                 .exclude(type=MouvementStock.Type.TRANSFERT).values_list("quantite", "cout_unitaire")):
        total_q += q
        total_v += q * c
    if total_q:
        return (total_v / total_q).quantize(Decimal("0.0001"))
    return article.prix_achat_ht


def ajuster(article, entrepot, nouvelle_quantite, *, par=None, motif="", cout_unitaire=None):
    """Inventaire : ramène le stock de l'article dans l'entrepôt à la quantité comptée."""
    ecart = Decimal(nouvelle_quantite) - quantite_en_stock(article, entrepot)
    if not ecart:
        return None
    return MouvementStock.objects.create(
        article=article, entrepot=entrepot, quantite=ecart, type=MouvementStock.Type.AJUSTEMENT,
        cout_unitaire=cout_unitaire if ecart > 0 else None, par=par,
        libelle=(motif or "Inventaire")[:200])


def transferer(article, origine, destination, quantite, *, par=None, series=()):
    quantite = Decimal(quantite)
    if origine == destination:
        raise ValidationError("Choisissez deux entrepôts différents.")
    if quantite <= 0:
        raise ValidationError("Quantité positive attendue.")
    if quantite > quantite_en_stock(article, origine):
        raise ValidationError(f"Stock insuffisant à {origine}.")
    series = list(series)
    if suivi_serie(article) and len(series) != quantite:
        raise ValidationError("Indiquez le n° de série de chaque pièce transférée.")
    pieces = list(NumeroSerie.objects.filter(article=article, numero__in=series, entrepot=origine,
                                             statut=NumeroSerie.Statut.EN_STOCK))
    if len(pieces) != len(series):
        raise ValidationError(f"N° de série absents de {origine}.")
    with transaction.atomic():
        libelle = f"Transfert {origine} → {destination}"
        MouvementStock.objects.create(article=article, entrepot=origine, quantite=-quantite,
                                      type=MouvementStock.Type.TRANSFERT, par=par, libelle=libelle)
        MouvementStock.objects.create(article=article, entrepot=destination, quantite=quantite,
                                      type=MouvementStock.Type.TRANSFERT, par=par, libelle=libelle)
        NumeroSerie.objects.filter(pk__in=[p.pk for p in pieces]).update(entrepot=destination)


class NumeroSerie(models.Model):
    class Statut(models.TextChoices):
        EN_STOCK = "en_stock", "En stock"
        LIVRE = "livre", "Livré"

    article = models.ForeignKey(Article, on_delete=models.PROTECT, related_name="numeros_serie")
    numero = models.CharField("numéro de série", max_length=100)
    statut = models.CharField(max_length=10, choices=Statut.choices, default=Statut.EN_STOCK)
    entrepot = models.ForeignKey(Entrepot, on_delete=models.PROTECT, null=True, blank=True,
                                 related_name="numeros_serie")
    client = models.ForeignKey(Client, on_delete=models.SET_NULL, null=True, blank=True,
                               related_name="numeros_serie_livres")
    ligne_reception = models.ForeignKey(LigneReception, on_delete=models.SET_NULL, null=True, blank=True,
                                        related_name="numeros_serie")
    ligne_livraison = models.ForeignKey("LigneLivraison", on_delete=models.SET_NULL, null=True, blank=True,
                                        related_name="pieces")
    cree_le = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["numero"]
        verbose_name = "numéro de série"
        verbose_name_plural = "numéros de série"
        constraints = [models.UniqueConstraint(fields=["article", "numero"], name="achats_serie_unique")]

    def __str__(self):
        return self.numero


# --- Bons de livraison ------------------------------------------------------------------------

class BonLivraison(models.Model):
    class Statut(models.TextChoices):
        BROUILLON = "brouillon", "Brouillon"
        LIVRE = "livre", "Livré"
        ANNULE = "annule", "Annulé"

    TONS = {"brouillon": "neutre", "livre": "ok", "annule": "alerte"}

    numero = models.CharField("numéro", max_length=20, unique=True, blank=True, editable=False)
    client = models.ForeignKey(Client, on_delete=models.PROTECT, related_name="bons_livraison")
    site = models.ForeignKey(Site, on_delete=models.SET_NULL, null=True, blank=True, related_name="+",
                             verbose_name="site de livraison")
    bon_commande = models.ForeignKey(BonCommande, on_delete=models.SET_NULL, null=True, blank=True,
                                     related_name="bons_livraison")
    entrepot = models.ForeignKey(Entrepot, on_delete=models.PROTECT, related_name="bons_livraison",
                                 verbose_name="sortie de l'entrepôt")
    statut = models.CharField(max_length=10, choices=Statut.choices, default=Statut.BROUILLON)
    livre_le = models.DateField("livré le", null=True, blank=True)
    notes = models.TextField("notes (imprimées)", blank=True)
    par = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True,
                            related_name="+")
    cree_le = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-cree_le"]
        verbose_name = "bon de livraison"
        verbose_name_plural = "bons de livraison"

    def __str__(self):
        return self.numero or "Bon de livraison"

    def save(self, *args, **kwargs):
        if self.numero:
            return super().save(*args, **kwargs)
        return numeroter(self, "BL")

    @property
    def ton(self):
        return self.TONS.get(self.statut, "neutre")

    @classmethod
    def depuis_bon_commande(cls, bc, entrepot=None, par=None):
        """Brouillon avec les produits du bon de commande."""
        with transaction.atomic():
            bl = cls.objects.create(client=bc.client, bon_commande=bc, site=bc.client.sites.first(),
                                    entrepot=entrepot or Entrepot.par_defaut(), par=par)
            for l in bc.lignes.select_related("article"):
                if l.type == LigneBonCommande.Type.PRODUIT:
                    LigneLivraison.objects.create(bon_livraison=bl, article=l.article, ligne_client=l,
                                                  libelle=l.libelle[:200], quantite=l.quantite)
        return bl

    def valider(self, par=None):
        """Livraison faite : sortie de stock des articles, séries attribuées au client."""
        if self.statut != self.Statut.BROUILLON:
            raise ValidationError("Ce bon de livraison est déjà validé ou annulé.")
        lignes = list(self.lignes.select_related("article", "article__reglage_stock"))
        if not lignes:
            raise ValidationError("Le bon de livraison n'a aucune ligne.")
        besoin = {}
        for l in lignes:
            if l.article and l.article.type == Article.Type.PRODUIT:
                besoin[l.article] = besoin.get(l.article, Decimal("0")) + l.quantite
        for article, q in besoin.items():
            dispo = quantite_en_stock(article, self.entrepot)
            if q > dispo:
                raise ValidationError(f"« {article.libelle} » : {q:g} à livrer, {dispo:g} en stock à {self.entrepot}.")
        pieces_par_ligne = {}
        for l in lignes:
            s = lire_series(l.numeros_serie)
            if suivi_serie(l.article) and len(s) != l.quantite:
                raise ValidationError(f"« {l.libelle} » : indiquez le n° de série de chaque pièce livrée.")
            if s and len(s) != l.quantite:
                raise ValidationError(f"« {l.libelle} » : autant de n° de série que de pièces, ou aucun.")
            pieces = list(NumeroSerie.objects.filter(article=l.article, numero__in=s, entrepot=self.entrepot,
                                                     statut=NumeroSerie.Statut.EN_STOCK))
            if len(pieces) != len(s):
                connus = {p.numero for p in pieces}
                raise ValidationError(f"N° de série absents du stock de {self.entrepot} : "
                                      f"{', '.join(x for x in s if x not in connus)}.")
            pieces_par_ligne[l.pk] = pieces
        with transaction.atomic():
            self.statut = self.Statut.LIVRE
            self.livre_le = self.livre_le or timezone.localdate()
            self.save(update_fields=["statut", "livre_le"])
            for l in lignes:
                if l.article and l.article.type == Article.Type.PRODUIT:
                    MouvementStock.objects.create(
                        article=l.article, entrepot=self.entrepot, quantite=-l.quantite,
                        type=MouvementStock.Type.LIVRAISON, cout_unitaire=cout_moyen(l.article),
                        ligne_livraison=l, par=par, date=self.livre_le,
                        libelle=f"Livraison {self.numero} · {self.client.nom}"[:200])
                NumeroSerie.objects.filter(pk__in=[p.pk for p in pieces_par_ligne[l.pk]]).update(
                    statut=NumeroSerie.Statut.LIVRE, client=self.client, entrepot=None, ligne_livraison=l)


class LigneLivraison(models.Model):
    bon_livraison = models.ForeignKey(BonLivraison, on_delete=models.CASCADE, related_name="lignes")
    article = models.ForeignKey(Article, on_delete=models.PROTECT, null=True, blank=True, related_name="+",
                                verbose_name="article du catalogue")
    ligne_client = models.ForeignKey(LigneBonCommande, on_delete=models.SET_NULL, null=True, blank=True,
                                     related_name="lignes_livraison")
    libelle = models.CharField("désignation", max_length=200)
    quantite = models.DecimalField("quantité", max_digits=10, decimal_places=2, default=1)
    numeros_serie = models.TextField("n° de série", blank=True, help_text="Un par ligne.")

    class Meta:
        ordering = ["id"]

    def __str__(self):
        return self.libelle
