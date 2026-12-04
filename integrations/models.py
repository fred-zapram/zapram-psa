from django.conf import settings
from django.db import models
from django.utils.translation import gettext_lazy as _
from django.utils.translation import ngettext


class Integration(models.Model):
    """Interrupteur, réglages ordinaires et état d'un connecteur. Aucun secret ici."""
    STATUTS = [("inconnu", _("Jamais testé")), ("ok", _("Connecté")), ("erreur", _("Erreur"))]

    code = models.SlugField("connecteur", max_length=50, unique=True)
    active = models.BooleanField(_("activé"), default=False)
    reglages = models.JSONField(_("réglages"), default=dict, blank=True)
    statut = models.CharField(max_length=10, choices=STATUTS, default="inconnu")
    message = models.TextField(_("dernier message"), blank=True)
    teste_le = models.DateTimeField(_("dernier test le"), null=True, blank=True)
    synchro_le = models.DateTimeField(_("dernière synchro le"), null=True, blank=True)
    modifie_le = models.DateTimeField(auto_now=True)
    modifie_par = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL,
                                    related_name="+")

    class Meta:
        ordering = ["code"]
        verbose_name = _("intégration")

    def __str__(self):
        c = self.connecteur
        return c.nom if c else self.code

    @property
    def connecteur(self):
        from .registre import classe
        c = classe(self.code)
        return c(self) if c else None


class JournalSynchro(models.Model):
    """Une exécution : test de connexion, synchro manuelle ou planifiée, ou événement reçu."""
    STATUTS = [("en_cours", _("En cours")), ("ok", _("Réussie")), ("partiel", _("Réussie avec erreurs")), ("erreur", _("Échec"))]
    ORIGINES = [("manuel", _("À la demande")), ("planifie", _("Planifiée")), ("test", _("Test de connexion")),
                ("evenement", _("Événement reçu"))]
    SENS = [("entrant", _("Vers le PSA")), ("sortant", _("Vers le logiciel")), ("deux", _("Dans les deux sens"))]

    integration = models.ForeignKey(Integration, on_delete=models.CASCADE, related_name="journal")
    action = models.CharField(max_length=50, blank=True)
    libelle = models.CharField(max_length=150, blank=True)
    sens = models.CharField(max_length=10, choices=SENS, default="entrant")
    origine = models.CharField(max_length=10, choices=ORIGINES, default="manuel")
    statut = models.CharField(max_length=10, choices=STATUTS, default="en_cours")
    debut = models.DateTimeField(auto_now_add=True)
    fin = models.DateTimeField(null=True, blank=True)
    par = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL, related_name="+")
    crees = models.PositiveIntegerField(default=0)
    mis_a_jour = models.PositiveIntegerField(default=0)
    ignores = models.PositiveIntegerField(default=0)
    erreurs = models.PositiveIntegerField(default=0)
    message = models.TextField(blank=True)
    details = models.JSONField(default=list, blank=True)  # lignes de détail (erreurs, notes), 200 au plus

    class Meta:
        ordering = ["-debut"]
        indexes = [models.Index(fields=["integration", "action", "-debut"])]
        verbose_name = "synchronisation"
        verbose_name_plural = _("journal des synchronisations")

    def __str__(self):
        return f"{self.integration.code} {self.action} {self.debut:%d/%m %H:%M}"

    MAX_DETAILS = 200

    # Compteurs utilisés par les connecteurs pendant une synchro (enregistrés à la fin).
    def cree(self, n=1):
        self.crees += n

    def maj(self, n=1):
        self.mis_a_jour += n

    def ignore(self, n=1):
        self.ignores += n

    def erreur(self, message):
        self.erreurs += 1
        self._detail("erreur", message)

    def note(self, message):
        self._detail("note", message)

    def _detail(self, genre, message):
        if len(self.details) < self.MAX_DETAILS:
            self.details.append({"genre": genre, "texte": str(message)[:500]})

    @property
    def duree(self):
        return (self.fin - self.debut) if self.fin else None

    @property
    def resume(self):
        textes = (
            (self.crees, lambda n: ngettext("%(n)s créé", "%(n)s créés", n)),
            (self.mis_a_jour, lambda n: ngettext("%(n)s mis à jour", "%(n)s mis à jour", n)),
            (self.ignores, lambda n: ngettext("%(n)s ignoré", "%(n)s ignorés", n)),
            (self.erreurs, lambda n: ngettext("%(n)s erreur", "%(n)s erreurs", n)),
        )
        return ", ".join(texte(n) % {"n": n} for n, texte in textes if n)


class LienExterne(models.Model):
    """Correspondance entre un objet d'un logiciel tiers et un client du PSA.

    Exemples : client Pennylane, appareil Mosyle, site Datto RMM, site UniFi. Le connecteur choisit
    son `genre` (« client », « site », « appareil »…). `client` vide = pas encore rattaché.
    """
    integration = models.CharField("connecteur", max_length=50, db_index=True)
    genre = models.CharField(max_length=50)
    id_externe = models.CharField(_("identifiant distant"), max_length=200)
    libelle = models.CharField(max_length=255, blank=True)
    client = models.ForeignKey("clients.Client", null=True, blank=True, on_delete=models.SET_NULL,
                               related_name="liens_externes")
    donnees = models.JSONField(default=dict, blank=True)
    vu_le = models.DateTimeField(_("vu dans le logiciel le"), null=True, blank=True)
    cree_le = models.DateTimeField(auto_now_add=True)
    modifie_le = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["integration", "genre", "libelle"]
        constraints = [models.UniqueConstraint(fields=["integration", "genre", "id_externe"], name="lien_externe_unique")]
        indexes = [models.Index(fields=["client", "integration"])]
        verbose_name = _("lien externe")
        verbose_name_plural = _("liens externes")

    def __str__(self):
        return f"{self.integration} {self.genre} {self.libelle or self.id_externe}"
