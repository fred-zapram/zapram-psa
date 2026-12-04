"""Documentation permanente des clients et journal des accès aux secrets.

Aucun secret n'est stocké ici : le texte ne contient que des références
{{secret:cle}} vers un élément du coffre 1Password du client (voir onepassword.py).
"""
import re
import unicodedata

from django.conf import settings
from django.db import models, transaction

from clients.models import Client

from . import plan, rendu
from django.utils.translation import gettext as _, gettext_lazy


def nom_coffre(client):
    """Nom par défaut du coffre 1Password d'un client : « <code client> - <nom> »
    (ex. « CU2701-0001 - Menuiserie Duval »). « / » et « " » sont
    remplacés, car ils casseraient les références op:// et les filtres de 1Password Connect."""
    nom = re.sub(r"\s+", " ", re.sub(r'[/"\\]', " ", str(client.nom))).strip()
    if client.code_client:
        return f"{client.code_client} - {nom}" if nom else client.code_client
    return f"Client {ascii_simple(client.nom)}"  # nom de coffre : jamais traduit


def ascii_simple(texte):
    t = unicodedata.normalize("NFD", str(texte)).encode("ascii", "ignore").decode()
    return re.sub(r"\s+", " ", re.sub(r"[^A-Za-z0-9 _.-]", " ", t)).strip()


class Documentation(models.Model):
    class TLP(models.TextChoices):
        CLEAR = "clear", "TLP:CLEAR"
        GREEN = "green", "TLP:GREEN"
        AMBER = "amber", "TLP:AMBER"
        AMBERSTRICT = "amberstrict", "TLP:AMBER+STRICT"
        RED = "red", "TLP:RED"

    client = models.OneToOneField(Client, on_delete=models.CASCADE, related_name="documentation")
    tlp = models.CharField(gettext_lazy("diffusion (TLP)"), max_length=12, choices=TLP.choices, default=TLP.RED)
    coffre_1password = models.CharField(
        gettext_lazy("coffre 1Password"), max_length=100, blank=True,
        help_text="Nom du coffre du client dans 1Password. Vide : « <code client> - <nom> », ex. « CU2701-0001 - Menuiserie Duval ».")
    image_disque = models.CharField(
        gettext_lazy("image disque des secrets"), max_length=80, blank=True,
        help_text="Nom du volume lu par \\importpassword. Vide : <code client>-IDs, ex. CUAAMM-0001-IDs.")
    cree_le = models.DateTimeField(gettext_lazy("créée le"), auto_now_add=True)
    modifie_le = models.DateTimeField(gettext_lazy("modifiée le"), auto_now=True)

    class Meta:
        verbose_name = "documentation"
        verbose_name_plural = "documentations"

    def __str__(self):
        return (_("Documentation · %(client)s") % {"client": self.client})

    @classmethod
    def pour(cls, client):
        """La documentation du client, créée avec le plan type au premier accès."""
        with transaction.atomic():
            doc, cree = cls.objects.get_or_create(client=client)
            if cree:
                Section.objects.bulk_create([
                    Section(documentation=doc, cle=cle, partie=p, chapitre=c, titre=s, ordre=i * 10)
                    for i, (cle, p, c, s) in enumerate(plan.PLAN)])
        return doc

    @property
    def coffre(self):
        if self.coffre_1password:
            return self.coffre_1password
        return nom_coffre(self.client)

    @property
    def volume(self):
        if self.image_disque:
            return self.image_disque
        if self.client.code_client:
            return f"{self.client.code_client}-IDs"
        mots = ascii_simple(self.client.nom).replace("-", " ").replace(".", " ").split()
        return "".join(m[:1].upper() + m[1:].lower() for m in mots) + "-IDs"

    def reference(self, cle, champ="password"):
        return f"op://{self.coffre}/{cle}/{champ}"

    def references(self):
        cles = []
        for s in self.sections.all():
            cles += rendu.references(s.contenu)
        return list(dict.fromkeys(cles))

    def avancement(self):
        etats = [s.etat for s in self.sections.all()]
        total = len(etats) or 1
        redigees, a_completer = etats.count("redigee"), etats.count("a_completer")
        return {"total": len(etats), "redigees": redigees, "a_completer": a_completer,
                "vides": etats.count("vide"), "pourcent": round((redigees + a_completer / 2) * 100 / total)}

    def ajouter_site(self, nom):
        """Un chapitre « Site : nom » (réseau, serveurs, imprimantes) avant les configurations."""
        n = 2
        while self.sections.filter(cle__startswith=f"site{n}-").exists():
            n += 1
        avant = self.sections.filter(cle="configs").first()
        base = (avant.ordre - 9) if avant else 1000
        self.sections.filter(ordre__gte=base).update(ordre=models.F("ordre") + 10)
        Section.objects.bulk_create([
            Section(documentation=self, cle=f"site{n}-{cle}", partie=plan.ETAT, chapitre=f"Site : {nom}",
                    titre=titre, ordre=base + i * 3) for i, (cle, titre) in enumerate(plan.SECTIONS_SITE)])


class Section(models.Model):
    documentation = models.ForeignKey(Documentation, on_delete=models.CASCADE, related_name="sections")
    cle = models.SlugField(max_length=40)
    partie = models.CharField(max_length=60)
    chapitre = models.CharField(max_length=120)
    titre = models.CharField("section", max_length=120, blank=True)
    ordre = models.PositiveIntegerField(default=0)
    contenu = models.TextField(blank=True)
    modifie_le = models.DateTimeField(gettext_lazy("modifiée le"), auto_now=True)
    modifie_par = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True,
                                    related_name="+", editable=False)

    class Meta:
        ordering = ["ordre", "id"]
        constraints = [models.UniqueConstraint(fields=["documentation", "cle"], name="section_unique_par_doc")]

    def __str__(self):
        return self.intitule

    @property
    def intitule(self):
        return self.titre or self.chapitre

    @property
    def etat(self):
        return rendu.etat(self.contenu)


class AccesSecret(models.Model):
    """Journal : qui a affiché ou copié quel secret, ou généré le PDF, quand. Jamais la valeur."""
    class Action(models.TextChoices):
        AFFICHAGE = "affichage", gettext_lazy("Secret affiché")
        COPIE = "copie", gettext_lazy("Secret copié")
        ECHEC = "echec", gettext_lazy("Échec de lecture")
        PDF = "pdf", gettext_lazy("PDF interne généré")
        PDF_CLIENT = "pdf_client", gettext_lazy("Copie client chiffrée générée")

    client = models.ForeignKey(Client, on_delete=models.CASCADE, related_name="acces_secrets")
    cle = models.CharField(gettext_lazy("clé"), max_length=120)
    action = models.CharField(max_length=10, choices=Action.choices)
    utilisateur = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True,
                                    related_name="+")
    adresse_ip = models.GenericIPAddressField(null=True, blank=True)
    date = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-date"]
        verbose_name = gettext_lazy("accès à un secret")
        verbose_name_plural = gettext_lazy("journal des accès aux secrets")
