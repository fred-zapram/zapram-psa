"""Gestion de projets : ce qui se réalise après un bon de commande.

Un projet appartient à un client et naît le plus souvent d'un bon de commande
(commandes.BonCommande). Ses tâches viennent de modèles de tâches réutilisables
(« Installation réseau UniFi », « Arrivée d'un utilisateur »…), des lignes du bon
de commande, ou sont ajoutées à la main. Le temps passé se saisit sur chaque tâche.
"""
from datetime import timedelta

from django.conf import settings
from django.db import IntegrityError, models, transaction
from django.utils import timezone

from clients.models import Client
from django.utils.formats import date_format
from django.utils.translation import gettext as _, gettext_lazy


def duree_lisible(minutes):
    minutes = int(minutes or 0)
    h, m = divmod(abs(minutes), 60)
    signe = "-" if minutes < 0 else ""
    if h and m:
        return f"{signe}{h} h {m:02d}"
    if h:
        return f"{signe}{h} h"
    return f"{signe}{m} min"


class ModeleProjet(models.Model):
    """Liste de tâches type, appliquée en un clic à un projet."""
    nom = models.CharField(max_length=120, unique=True)
    description = models.TextField(blank=True)
    actif = models.BooleanField(default=True)
    modifie_le = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["nom"]
        verbose_name = gettext_lazy("modèle de tâches")
        verbose_name_plural = gettext_lazy("modèles de tâches")

    def __str__(self):
        return self.nom

    @property
    def estimation_min(self):
        return sum(t.estimation_min or 0 for t in self.taches.all())

    def appliquer(self, projet):
        """Copie les tâches du modèle à la suite de celles du projet. Renvoie les tâches créées."""
        depart = projet.date_debut or timezone.localdate()
        ordre = (projet.taches.aggregate(m=models.Max("ordre"))["m"] or 0) + 1
        creees = []
        for i, t in enumerate(self.taches.all()):
            creees.append(Tache.objects.create(
                projet=projet, titre=t.titre, description=t.description, etape=t.etape,
                estimation_min=t.estimation_min, ordre=ordre + i,
                echeance=depart + timedelta(days=t.decalage_jours) if t.decalage_jours is not None else None))
        return creees


class ModeleTache(models.Model):
    modele = models.ForeignKey(ModeleProjet, on_delete=models.CASCADE, related_name="taches")
    titre = models.CharField(max_length=200)
    etape = models.CharField(gettext_lazy("étape"), max_length=60, blank=True,
                             help_text=gettext_lazy("Regroupe les tâches : Préparation, Installation, Recette…"))
    description = models.TextField(blank=True)
    estimation_min = models.PositiveIntegerField(gettext_lazy("estimation (min)"), null=True, blank=True)
    decalage_jours = models.PositiveIntegerField(
        gettext_lazy("échéance (jours après le début)"), null=True, blank=True,
        help_text=gettext_lazy("Vide : pas d'échéance. 0 : le jour du début du projet."))
    ordre = models.PositiveIntegerField(default=0)

    class Meta:
        ordering = ["ordre", "id"]
        verbose_name = gettext_lazy("tâche du modèle")
        verbose_name_plural = gettext_lazy("tâches du modèle")

    def __str__(self):
        return self.titre


class Projet(models.Model):
    class Statut(models.TextChoices):
        A_DEMARRER = "a_demarrer", gettext_lazy("À démarrer")
        EN_COURS = "en_cours", gettext_lazy("En cours")
        EN_PAUSE = "en_pause", gettext_lazy("En pause")
        TERMINE = "termine", gettext_lazy("Terminé")
        ANNULE = "annule", gettext_lazy("Annulé")

    TONS = {"a_demarrer": "neutre", "en_cours": "info", "en_pause": "attention",
            "termine": "ok", "annule": "alerte"}

    numero = models.CharField(gettext_lazy("numéro"), max_length=20, unique=True, blank=True, editable=False)
    nom = models.CharField(max_length=200)
    client = models.ForeignKey(Client, on_delete=models.PROTECT, related_name="projets")
    bon_commande = models.ForeignKey("commandes.BonCommande", on_delete=models.SET_NULL, null=True, blank=True,
                                     related_name="projets", verbose_name=gettext_lazy("bon de commande"))
    responsable = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True,
                                    related_name="projets")
    statut = models.CharField(max_length=12, choices=Statut.choices, default=Statut.A_DEMARRER)
    date_debut = models.DateField(gettext_lazy("début"), null=True, blank=True)
    date_fin_prevue = models.DateField(gettext_lazy("fin prévue"), null=True, blank=True)
    description = models.TextField(blank=True)
    cree_le = models.DateTimeField(gettext_lazy("créé le"), auto_now_add=True)
    modifie_le = models.DateTimeField(auto_now=True)
    termine_le = models.DateField(gettext_lazy("terminé le"), null=True, blank=True, editable=False)

    class Meta:
        ordering = ["-cree_le"]
        verbose_name = "projet"
        verbose_name_plural = "projets"

    def __str__(self):
        return f"{self.numero} · {self.nom}" if self.numero else self.nom

    def save(self, *args, **kwargs):
        if self.numero:
            return super().save(*args, **kwargs)
        annee = timezone.localdate().year
        for _x in range(5):
            n = Projet.objects.filter(numero__startswith=f"PRJ{annee}-").count() + 1
            while Projet.objects.filter(numero=f"PRJ{annee}-{n:03d}").exists():
                n += 1
            self.numero = f"PRJ{annee}-{n:03d}"
            try:
                with transaction.atomic():
                    return super().save(*args, **kwargs)
            except IntegrityError:
                if not Projet.objects.filter(numero=self.numero).exclude(pk=self.pk).exists():
                    raise
                self.numero = ""
        raise IntegrityError(_("Impossible d'attribuer un numéro de projet unique."))

    @property
    def ton(self):
        return self.TONS.get(self.statut, "neutre")

    @property
    def est_ouvert(self):
        return self.statut not in (self.Statut.TERMINE, self.Statut.ANNULE)

    @property
    def en_retard(self):
        return bool(self.est_ouvert and self.date_fin_prevue and self.date_fin_prevue < timezone.localdate())

    # Les chiffres ci-dessous lisent self.taches.all() : penser au prefetch_related("taches") dans les listes.
    @property
    def nb_taches(self):
        return sum(1 for t in self.taches.all() if t.statut != Tache.Statut.ANNULEE)

    @property
    def nb_faites(self):
        return sum(1 for t in self.taches.all() if t.statut == Tache.Statut.FAITE)

    @property
    def avancement(self):
        total = self.nb_taches
        return round(100 * self.nb_faites / total) if total else 0

    @property
    def estimation_min(self):
        return sum(t.estimation_min or 0 for t in self.taches.all() if t.statut != Tache.Statut.ANNULEE)

    @property
    def temps_passe_min(self):
        return (SaisieTempsTache.objects.filter(tache__projet=self)
                .aggregate(s=models.Sum("duree_min"))["s"] or 0)

    def demarrer(self):
        if self.statut == self.Statut.A_DEMARRER:
            self.statut = self.Statut.EN_COURS
            if not self.date_debut:
                self.date_debut = timezone.localdate()
            self.save(update_fields=["statut", "date_debut", "modifie_le"])

    def changer_statut(self, statut):
        self.statut = statut
        champs = ["statut", "modifie_le"]
        if statut == self.Statut.TERMINE:
            self.termine_le = timezone.localdate()
            champs.append("termine_le")
        elif statut == self.Statut.EN_COURS and not self.date_debut:
            self.date_debut = timezone.localdate()
            champs.append("date_debut")
        self.save(update_fields=champs)

    def importer_lignes_bc(self):
        """Une tâche par ligne de service ou d'intervention du bon de commande."""
        from commandes.models import LigneBonCommande
        if not self.bon_commande_id:
            return []
        types = (LigneBonCommande.Type.SERVICE, LigneBonCommande.Type.INTERVENTION)
        ordre = (self.taches.aggregate(m=models.Max("ordre"))["m"] or 0) + 1
        creees = []
        for i, l in enumerate(self.bon_commande.lignes.filter(type__in=types)):
            etape = _("Sur place") if l.type == LigneBonCommande.Type.INTERVENTION else _("À distance")
            creees.append(Tache.objects.create(projet=self, titre=l.libelle, etape=etape, ordre=ordre + i,
                                               ligne_bc=l))
        return creees


class Tache(models.Model):
    class Statut(models.TextChoices):
        A_FAIRE = "a_faire", gettext_lazy("À faire")
        EN_COURS = "en_cours", gettext_lazy("En cours")
        EN_ATTENTE = "en_attente", gettext_lazy("En attente")
        FAITE = "faite", gettext_lazy("Faite")
        ANNULEE = "annulee", gettext_lazy("Annulée")

    class Priorite(models.TextChoices):
        BASSE = "basse", gettext_lazy("Basse")
        NORMALE = "normale", gettext_lazy("Normale")
        HAUTE = "haute", gettext_lazy("Haute")

    COLONNES = (Statut.A_FAIRE, Statut.EN_COURS, Statut.EN_ATTENTE, Statut.FAITE)
    TONS = {"a_faire": "neutre", "en_cours": "info", "en_attente": "attention", "faite": "ok", "annulee": "neutre"}

    projet = models.ForeignKey(Projet, on_delete=models.CASCADE, related_name="taches")
    titre = models.CharField(max_length=200)
    etape = models.CharField(gettext_lazy("étape"), max_length=60, blank=True)
    description = models.TextField(blank=True)
    statut = models.CharField(max_length=12, choices=Statut.choices, default=Statut.A_FAIRE)
    priorite = models.CharField(gettext_lazy("priorité"), max_length=8, choices=Priorite.choices, default=Priorite.NORMALE)
    assigne = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True,
                                related_name="taches_projet", verbose_name=gettext_lazy("assignée à"))
    echeance = models.DateField(gettext_lazy("échéance"), null=True, blank=True)
    estimation_min = models.PositiveIntegerField(gettext_lazy("estimation (min)"), null=True, blank=True)
    ordre = models.PositiveIntegerField(default=0)
    ligne_bc = models.ForeignKey("commandes.LigneBonCommande", on_delete=models.SET_NULL, null=True, blank=True,
                                 related_name="taches", verbose_name=gettext_lazy("ligne du bon de commande"), editable=False)
    cree_le = models.DateTimeField(gettext_lazy("créée le"), auto_now_add=True)
    faite_le = models.DateTimeField(gettext_lazy("faite le"), null=True, blank=True, editable=False)

    class Meta:
        ordering = ["ordre", "id"]
        verbose_name = gettext_lazy("tâche")
        verbose_name_plural = gettext_lazy("tâches")

    def __str__(self):
        return self.titre

    def save(self, *args, **kwargs):
        if self.statut == self.Statut.FAITE and not self.faite_le:
            self.faite_le = timezone.now()
        elif self.statut != self.Statut.FAITE:
            self.faite_le = None
        champs = kwargs.get("update_fields")
        if champs is not None and "statut" in champs and "faite_le" not in champs:
            kwargs["update_fields"] = list(champs) + ["faite_le"]
        super().save(*args, **kwargs)
        # Première tâche commencée ou faite : le projet démarre.
        if self.statut in (self.Statut.EN_COURS, self.Statut.FAITE):
            self.projet.demarrer()

    @property
    def ton(self):
        return self.TONS.get(self.statut, "neutre")

    @property
    def en_retard(self):
        return bool(self.echeance and self.statut not in (self.Statut.FAITE, self.Statut.ANNULEE)
                    and self.echeance < timezone.localdate())

    @property
    def temps_passe_min(self):
        return sum(s.duree_min for s in self.saisies_temps.all())


class SaisieTempsTache(models.Model):
    """Temps passé sur une tâche de projet (saisi à la main ou par le chrono)."""
    tache = models.ForeignKey(Tache, on_delete=models.CASCADE, related_name="saisies_temps")
    intervenant = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True,
                                    related_name="+")
    date = models.DateField(default=timezone.localdate)
    duree_min = models.PositiveIntegerField(gettext_lazy("durée (min)"))
    description = models.CharField(max_length=300, blank=True)
    cree_le = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-date", "-id"]
        verbose_name = gettext_lazy("temps passé sur une tâche")
        verbose_name_plural = gettext_lazy("temps passé sur les tâches")

    def __str__(self):
        return (_("%(tache)s · %(duree_min)s min (%(date)s)") % {"tache": self.tache, "duree_min": self.duree_min, "date": date_format(self.date, "SHORT_DATE_FORMAT")})

    @property
    def duree_texte(self):
        return duree_lisible(self.duree_min)
