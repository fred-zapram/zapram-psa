"""Bons de commande : ce qui suit la signature d'un devis.

Quand un devis (commercial.Proposition) passe à « acceptée », que ce soit par la
signature électronique dans Docuseal ou à la main, un bon de commande est créé
en brouillon avec les lignes du devis (voir signaux.py). Il sert à décider :

- s'il faut prendre rendez-vous avec le client (lignes « intervention sur place ») ;
- s'il faut commander des articles chez un fournisseur (lignes « à commander ») ;

et de base à la facturation (acomptes, mensualités, solde), traitée à part.
"""
import re
from decimal import Decimal

from django.conf import settings
from django.db import IntegrityError, models, transaction
from django.utils import timezone

from catalogue.models import Article
from clients.models import Client, Contact
from commercial.models import Opportunite, Prestation, Proposition

# Libellés qui annoncent un passage chez le client.
MOTS_SUR_PLACE = re.compile(
    r"sur place|sur site|install|intervention|d[ée]placement|mise en (service|place)|c[âa]blage|"
    r"brassage|montage|livraison et",
    re.IGNORECASE)


class BonCommande(models.Model):
    class Statut(models.TextChoices):
        BROUILLON = "brouillon", "Brouillon"
        CONFIRME = "confirme", "Confirmé"
        EN_COURS = "en_cours", "En cours"
        TERMINE = "termine", "Terminé"
        ANNULE = "annule", "Annulé"

    TONS = {"brouillon": "neutre", "confirme": "info", "en_cours": "attention",
            "termine": "ok", "annule": "alerte"}

    numero = models.CharField("numéro", max_length=20, unique=True, blank=True, editable=False)
    client = models.ForeignKey(Client, on_delete=models.PROTECT, related_name="bons_commande")
    opportunite = models.ForeignKey(Opportunite, on_delete=models.SET_NULL, null=True, blank=True,
                                    related_name="bons_commande", verbose_name="affaire")
    proposition = models.OneToOneField(Proposition, on_delete=models.PROTECT, null=True, blank=True,
                                       related_name="bon_commande", verbose_name="devis d'origine")
    contact = models.ForeignKey(Contact, on_delete=models.SET_NULL, null=True, blank=True,
                                related_name="bons_commande",
                                help_text="Personne à qui proposer le rendez-vous.")
    objet = models.CharField(max_length=200, blank=True)
    statut = models.CharField(max_length=10, choices=Statut.choices, default=Statut.BROUILLON)
    notes = models.TextField("notes internes", blank=True)
    signe_le = models.DateTimeField("devis signé le", null=True, blank=True)
    signataire = models.CharField(max_length=200, blank=True)
    rdv_propose_le = models.DateTimeField("lien de RDV envoyé le", null=True, blank=True,
                                          editable=False)
    responsable = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL,
                                    null=True, blank=True, related_name="bons_commande")
    cree_le = models.DateTimeField("créé le", auto_now_add=True)
    modifie_le = models.DateTimeField(auto_now=True)
    confirme_le = models.DateField("confirmé le", null=True, blank=True, editable=False)

    class Meta:
        ordering = ["-cree_le"]
        verbose_name = "bon de commande"
        verbose_name_plural = "bons de commande"

    def __str__(self):
        return self.numero or "Bon de commande"

    def save(self, *args, **kwargs):
        if self.numero:
            return super().save(*args, **kwargs)
        annee = timezone.localdate().year
        for _ in range(5):
            n = BonCommande.objects.filter(numero__startswith=f"BC{annee}-").count() + 1
            while BonCommande.objects.filter(numero=f"BC{annee}-{n:03d}").exists():
                n += 1
            self.numero = f"BC{annee}-{n:03d}"
            try:
                with transaction.atomic():
                    return super().save(*args, **kwargs)
            except IntegrityError:
                if not BonCommande.objects.filter(numero=self.numero).exclude(pk=self.pk).exists():
                    raise
                self.numero = ""
        raise IntegrityError("Impossible d'attribuer un numéro de bon de commande unique.")

    # --- Montants (base de la facturation) ---------------------------------

    @property
    def total_ponctuel(self):
        return sum((l.total for l in self.lignes.all() if not l.recurrent), Decimal("0"))

    @property
    def total_mensuel(self):
        return sum((l.total for l in self.lignes.all() if l.recurrent), Decimal("0"))

    # --- Ce qu'il reste à faire --------------------------------------------

    @property
    def ton(self):
        return self.TONS.get(self.statut, "neutre")

    @property
    def est_ouvert(self):
        return self.statut not in (self.Statut.TERMINE, self.Statut.ANNULE)

    @property
    def lignes_sur_place(self):
        return [l for l in self.lignes.all() if l.type == LigneBonCommande.Type.INTERVENTION]

    @property
    def lignes_a_commander(self):
        return [l for l in self.lignes.all()
                if l.approvisionnement == LigneBonCommande.Appro.A_COMMANDER]

    @property
    def rdv_confirme(self):
        return next((r for r in self.rendez_vous.all() if r.statut == RendezVous.Statut.CONFIRME
                     and r.debut >= timezone.now()), None)

    @property
    def besoin_rdv(self):
        """Une intervention sur place est prévue et aucun rendez-vous n'est encore pris."""
        if not self.est_ouvert or not self.lignes_sur_place:
            return False
        return not any(r.statut == RendezVous.Statut.CONFIRME for r in self.rendez_vous.all())

    @property
    def email_rdv(self):
        if self.contact and self.contact.email:
            return self.contact.email
        return self.client.email

    def confirmer(self):
        self.statut = self.Statut.CONFIRME
        self.confirme_le = timezone.localdate()
        self.save(update_fields=["statut", "confirme_le", "modifie_le"])

    def avancer(self):
        """Premier pas concret (commande passée, RDV pris) : un BC confirmé passe en cours."""
        if self.statut in (self.Statut.BROUILLON, self.Statut.CONFIRME):
            if self.statut == self.Statut.BROUILLON:
                self.confirme_le = timezone.localdate()
            self.statut = self.Statut.EN_COURS
            self.save(update_fields=["statut", "confirme_le", "modifie_le"])

    @classmethod
    def depuis_devis(cls, proposition, utilisateur=None):
        """Crée le bon de commande brouillon d'un devis accepté. Idempotent."""
        existant = cls.objects.filter(proposition=proposition).first()
        if existant:
            return existant, False
        o = proposition.opportunite
        signature = getattr(proposition, "signature", None)
        with transaction.atomic():
            bc = cls.objects.create(
                client=o.client, opportunite=o, proposition=proposition, contact=o.contact,
                objet=proposition.objet or o.intitule,
                responsable=o.responsable or utilisateur,
                signe_le=getattr(signature, "signee_le", None),
                signataire=getattr(signature, "signataire_nom", "") or "")
            for ligne in proposition.lignes.all():
                LigneBonCommande.objects.create(bon_commande=bc, **LigneBonCommande.depuis_ligne_devis(ligne))
            bc.planifier_suites()
        return bc, True

    def planifier_suites(self):
        """Relances à faire : prendre RDV, passer les commandes fournisseurs."""
        from commercial.models import Activite
        commun = {"client": self.client, "opportunite": self.opportunite,
                  "responsable": self.responsable}
        if self.lignes_sur_place:
            Activite.objects.create(type=Activite.Type.RDV,
                                    objet=f"Prendre rendez-vous pour le bon de commande {self.numero}",
                                    **commun)
        if self.lignes_a_commander:
            Activite.objects.create(type=Activite.Type.TACHE,
                                    objet=f"Commander le matériel du bon de commande {self.numero}",
                                    **commun)

    def relances_rdv(self):
        from commercial.models import Activite
        return Activite.objects.filter(fait=False, type=Activite.Type.RDV,
                                       objet__endswith=f"bon de commande {self.numero}")


class LigneBonCommande(models.Model):
    class Type(models.TextChoices):
        PRODUIT = "produit", "Produit à livrer"
        SERVICE = "service", "Service à distance"
        INTERVENTION = "intervention", "Intervention sur place"
        ABONNEMENT = "abonnement", "Abonnement"

    class Appro(models.TextChoices):
        NON_REQUIS = "non_requis", "Rien à commander"
        A_COMMANDER = "a_commander", "À commander"
        COMMANDE = "commande", "Commandé"
        RECU = "recu", "Reçu"

    TONS_APPRO = {"non_requis": "neutre", "a_commander": "attention", "commande": "info",
                  "recu": "ok"}

    bon_commande = models.ForeignKey(BonCommande, on_delete=models.CASCADE, related_name="lignes")
    article = models.ForeignKey(Article, on_delete=models.SET_NULL, null=True, blank=True,
                                related_name="lignes_commande", verbose_name="article du catalogue")
    prestation = models.ForeignKey(Prestation, on_delete=models.SET_NULL, null=True, blank=True,
                                   related_name="+")
    libelle = models.CharField("libellé", max_length=200)
    quantite = models.DecimalField("quantité", max_digits=8, decimal_places=2, default=1)
    prix_unitaire = models.DecimalField("prix unitaire HT", max_digits=10, decimal_places=2)
    remise = models.DecimalField("remise (%)", max_digits=5, decimal_places=2, default=0)
    recurrent = models.BooleanField("mensuel", default=False)
    type = models.CharField(max_length=12, choices=Type.choices, default=Type.SERVICE)
    approvisionnement = models.CharField(max_length=12, choices=Appro.choices,
                                         default=Appro.NON_REQUIS)
    fournisseur = models.CharField(max_length=100, blank=True)
    reference_fournisseur = models.CharField("référence fournisseur", max_length=80, blank=True)
    commande_fournisseur = models.CharField("n° de commande fournisseur", max_length=60, blank=True)
    commande_le = models.DateField("commandé le", null=True, blank=True)

    class Meta:
        ordering = ["id"]
        verbose_name = "ligne de bon de commande"

    def __str__(self):
        return self.libelle

    @property
    def total(self):
        brut = self.quantite * self.prix_unitaire
        if self.remise:
            brut = brut * (Decimal("100") - self.remise) / Decimal("100")
        return brut.quantize(Decimal("0.01"))

    @property
    def ton_appro(self):
        return self.TONS_APPRO.get(self.approvisionnement, "neutre")

    @staticmethod
    def depuis_ligne_devis(ligne):
        """Champs d'une ligne de BC déduits d'une ligne de devis.

        Le devis ne dit pas ce qui se fait sur place ni ce qui s'achète : on le devine
        (article du catalogue de même libellé, mots du libellé), et on corrige sur le BC.
        """
        valeurs = {
            "prestation": ligne.prestation, "libelle": ligne.libelle, "quantite": ligne.quantite,
            "prix_unitaire": ligne.prix_unitaire, "recurrent": ligne.recurrent,
            "remise": getattr(ligne, "remise", None) or Decimal("0"),
        }
        article = (Article.objects.filter(libelle__iexact=ligne.libelle.strip(), actif=True).first()
                   or Article.objects.filter(reference__iexact=ligne.libelle.strip()).first())
        valeurs["article"] = article
        if ligne.recurrent:
            valeurs["type"] = LigneBonCommande.Type.ABONNEMENT
        elif article and article.type == Article.Type.PRODUIT:
            valeurs["type"] = LigneBonCommande.Type.PRODUIT
        elif MOTS_SUR_PLACE.search(ligne.libelle):
            valeurs["type"] = LigneBonCommande.Type.INTERVENTION
        else:
            valeurs["type"] = LigneBonCommande.Type.SERVICE
        if valeurs["type"] == LigneBonCommande.Type.PRODUIT:
            valeurs["approvisionnement"] = LigneBonCommande.Appro.A_COMMANDER
            valeurs["fournisseur"] = article.fournisseur if article else ""
            valeurs["reference_fournisseur"] = article.reference_fabricant if article else ""
        return valeurs


class RendezVous(models.Model):
    class Statut(models.TextChoices):
        CONFIRME = "confirme", "Confirmé"
        ANNULE = "annule", "Annulé"

    class Source(models.TextChoices):
        CALDIY = "caldiy", "Pris par le client sur cal.diy"
        AGENDA = "agenda", "Planifié dans le PSA"

    bon_commande = models.ForeignKey(BonCommande, on_delete=models.CASCADE,
                                     related_name="rendez_vous")
    debut = models.DateTimeField("début")
    fin = models.DateTimeField()
    lieu = models.CharField(max_length=300, blank=True)
    statut = models.CharField(max_length=10, choices=Statut.choices, default=Statut.CONFIRME)
    source = models.CharField(max_length=10, choices=Source.choices, default=Source.AGENDA)
    uid = models.CharField("identifiant de l'événement", max_length=200, blank=True, db_index=True)
    agenda_ok = models.BooleanField("inscrit dans l'agenda Nextcloud", default=False)
    participant = models.CharField(max_length=200, blank=True)
    cree_le = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["debut"]
        verbose_name = "rendez-vous"
        verbose_name_plural = "rendez-vous"

    def __str__(self):
        return f"{self.bon_commande} · {timezone.localtime(self.debut):%d/%m/%Y %H:%M}"
