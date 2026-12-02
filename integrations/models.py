from django.conf import settings
from django.db import models


class Integration(models.Model):
    """Interrupteur, réglages ordinaires et état d'un connecteur. Aucun secret ici."""
    STATUTS = [("inconnu", "Jamais testé"), ("ok", "Connecté"), ("erreur", "Erreur")]

    code = models.SlugField("connecteur", max_length=50, unique=True)
    active = models.BooleanField("activé", default=False)
    reglages = models.JSONField("réglages", default=dict, blank=True)
    statut = models.CharField(max_length=10, choices=STATUTS, default="inconnu")
    message = models.TextField("dernier message", blank=True)
    teste_le = models.DateTimeField("dernier test le", null=True, blank=True)
    synchro_le = models.DateTimeField("dernière synchro le", null=True, blank=True)
    modifie_le = models.DateTimeField(auto_now=True)
    modifie_par = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL,
                                    related_name="+")

    class Meta:
        ordering = ["code"]
        verbose_name = "intégration"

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
    STATUTS = [("en_cours", "En cours"), ("ok", "Réussie"), ("partiel", "Réussie avec erreurs"), ("erreur", "Échec")]
    ORIGINES = [("manuel", "À la demande"), ("planifie", "Planifiée"), ("test", "Test de connexion"),
                ("evenement", "Événement reçu")]
    SENS = [("entrant", "Vers le PSA"), ("sortant", "Vers le logiciel"), ("deux", "Dans les deux sens")]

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
        verbose_name_plural = "journal des synchronisations"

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
        morceaux = []
        for n, mot in ((self.crees, "créé"), (self.mis_a_jour, "mis à jour"), (self.ignores, "ignoré"),
                       (self.erreurs, "erreur")):
            if n:
                pluriel = "s" if n > 1 else ""
                morceaux.append(f"{n} {mot}{pluriel}" if mot != "mis à jour" else f"{n} {mot}")
        return ", ".join(morceaux)


class LienExterne(models.Model):
    """Correspondance entre un objet d'un logiciel tiers et un client du PSA.

    Exemples : client Pennylane, appareil Mosyle, site Datto RMM, site UniFi. Le connecteur choisit
    son `genre` (« client », « site », « appareil »…). `client` vide = pas encore rattaché.
    """
    integration = models.CharField("connecteur", max_length=50, db_index=True)
    genre = models.CharField(max_length=50)
    id_externe = models.CharField("identifiant distant", max_length=200)
    libelle = models.CharField(max_length=255, blank=True)
    client = models.ForeignKey("clients.Client", null=True, blank=True, on_delete=models.SET_NULL,
                               related_name="liens_externes")
    donnees = models.JSONField(default=dict, blank=True)
    vu_le = models.DateTimeField("vu dans le logiciel le", null=True, blank=True)
    cree_le = models.DateTimeField(auto_now_add=True)
    modifie_le = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["integration", "genre", "libelle"]
        constraints = [models.UniqueConstraint(fields=["integration", "genre", "id_externe"], name="lien_externe_unique")]
        indexes = [models.Index(fields=["client", "integration"])]
        verbose_name = "lien externe"
        verbose_name_plural = "liens externes"

    def __str__(self):
        return f"{self.integration} {self.genre} {self.libelle or self.id_externe}"
