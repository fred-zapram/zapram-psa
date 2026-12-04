"""Appareils et alertes repris de Datto RMM, reliés aux clients et aux tickets.

Les sites Datto sont des liens externes génériques (integrations.LienExterne, genre « site ») :
c'est là que se pose le rattachement site Datto → client. Datto reste la source des appareils
et des alertes, relus à chaque synchronisation ; seul le lien alerte → ticket appartient au PSA.
"""
from django.db import models

from integrations.models import LienExterne
from django.utils.translation import gettext_lazy as _

CODE = "datto"


def sites():
    return LienExterne.objects.filter(integration=CODE, genre="site")


class Priorite(models.TextChoices):
    CRITIQUE = "Critical", _("Critique")
    HAUTE = "High", _("Haute")
    MOYENNE = "Moderate", _("Moyenne")
    BASSE = "Low", _("Basse")
    INFORMATION = "Information", _("Information")
    INCONNUE = "Unknown", _("Inconnue")


# Gravité croissante, pour le seuil de création des tickets.
RANG_PRIORITE = {"Unknown": 0, "Information": 1, "Low": 2, "Moderate": 3, "High": 4, "Critical": 5}
TON_PRIORITE = {"Critical": "alerte", "High": "alerte", "Moderate": "attention", "Low": "info",
                "Information": "neutre", "Unknown": "neutre"}


class AppareilDatto(models.Model):
    uid = models.CharField(max_length=64, unique=True)
    site = models.ForeignKey(LienExterne, on_delete=models.CASCADE, related_name="appareils_datto")
    nom_hote = models.CharField("nom", max_length=200)
    description = models.CharField(max_length=300, blank=True)
    categorie = models.CharField(_("catégorie"), max_length=50, blank=True)
    type = models.CharField(max_length=50, blank=True)
    systeme = models.CharField(_("système"), max_length=200, blank=True)
    dernier_utilisateur = models.CharField(_("dernier utilisateur"), max_length=200, blank=True)
    en_ligne = models.BooleanField(default=False)
    vu_le = models.DateTimeField(_("vu le"), null=True, blank=True)
    ip_interne = models.CharField(_("IP interne"), max_length=100, blank=True)
    ip_externe = models.CharField(_("IP externe"), max_length=100, blank=True)
    antivirus = models.CharField(max_length=100, blank=True)
    etat_antivirus = models.CharField(_("état de l'antivirus"), max_length=40, blank=True)
    etat_correctifs = models.CharField(_("état des correctifs"), max_length=40, blank=True)
    redemarrage_requis = models.BooleanField(_("redémarrage requis"), default=False)
    url_portail = models.URLField(max_length=500, blank=True)
    url_distance = models.URLField(_("prise en main"), max_length=500, blank=True)
    relu_le = models.DateTimeField(_("relu le"), auto_now=True)

    class Meta:
        ordering = ["nom_hote"]
        verbose_name = _("appareil Datto RMM")
        verbose_name_plural = _("appareils Datto RMM")

    def __str__(self):
        return self.nom_hote

    ANTIVIRUS = {"RunningAndUpToDate": ("ok", _("À jour")), "RunningAndNotUpToDate": ("attention", _("Pas à jour")),
                 "NotRunning": ("alerte", _("Arrêté")), "NotDetected": ("neutre", _("Absent"))}
    CORRECTIFS = {"FullyPatched": ("ok", _("À jour")), "ApprovedPending": ("attention", _("En attente")),
                  "RebootRequired": ("attention", _("Redémarrage")), "InstallError": ("alerte", _("Erreur")),
                  "NoPolicy": ("neutre", _("Sans politique")), "NoData": ("neutre", _("Inconnu"))}

    @property
    def antivirus_affiche(self):
        return self.ANTIVIRUS.get(self.etat_antivirus, ("neutre", self.etat_antivirus or "Inconnu"))

    @property
    def correctifs_affiches(self):
        return self.CORRECTIFS.get(self.etat_correctifs, ("neutre", self.etat_correctifs or "Inconnu"))


class AlerteDatto(models.Model):
    uid = models.CharField(max_length=64, unique=True)
    site = models.ForeignKey(LienExterne, on_delete=models.SET_NULL, null=True, blank=True,
                             related_name="alertes_datto")
    appareil = models.ForeignKey(AppareilDatto, on_delete=models.SET_NULL, null=True, blank=True,
                                 related_name="alertes")
    nom_appareil = models.CharField("appareil", max_length=200, blank=True)
    priorite = models.CharField(_("priorité"), max_length=12, choices=Priorite.choices, default=Priorite.INCONNUE)
    diagnostic = models.TextField(blank=True)
    nature = models.CharField(max_length=60, blank=True, help_text=_("Type de moniteur (@class du contexte Datto)."))
    contexte = models.JSONField(default=dict, blank=True)
    ouverte_le = models.DateTimeField(_("ouverte le"), null=True, blank=True)
    resolue_le = models.DateTimeField(_("résolue le"), null=True, blank=True)
    ticket = models.ForeignKey("support.Ticket", on_delete=models.SET_NULL, null=True, blank=True,
                               related_name="alertes_datto")

    class Meta:
        ordering = ["-ouverte_le"]
        verbose_name = _("alerte Datto RMM")
        verbose_name_plural = _("alertes Datto RMM")

    def __str__(self):
        return f"{self.get_priorite_display()} · {self.nom_appareil} · {self.resume}"

    @property
    def ouverte(self):
        return self.resolue_le is None

    @property
    def ton(self):
        return TON_PRIORITE.get(self.priorite, "neutre")

    @property
    def resume(self):
        lignes = (self.diagnostic or "").strip().splitlines()
        return (lignes[0].strip() if lignes else self.libelle_nature)[:120]

    NATURES = {
        "online_offline_status_ctx": _("Appareil hors ligne"), "perf_resource_usage_ctx": _("Ressources (processeur, mémoire)"),
        "perf_disk_usage_ctx": _("Espace disque"), "perf_mon_ctx": _("Compteur de performance"),
        "comp_script_ctx": _("Script de surveillance"), "eventlog_ctx": _("Journal d'événements"),
        "patch_ctx": _("Correctifs"), "antivirus_ctx": "Antivirus", "srvc_status_ctx": _("Service Windows"),
        "process_status_ctx": _("Processus"), "srvc_resource_usage_ctx": _("Ressources d'un service"),
        "process_resource_usage_ctx": _("Ressources d'un processus"), "ping_ctx": "Ping",
        "wmi_ctx": "WMI", "fs_object_ctx": _("Fichier ou dossier"), "disk_health_ctx": _("Santé du disque"),
        "fan_ctx": "Ventilateur", "psu_ctx": "Alimentation", "temperature_ctx": "Température",
        "custom_snmp_ctx": "SNMP", "ransomware_ctx": "Rançongiciel", "sec_management_ctx": "Sécurité",
        "sw_action_ctx": "Logiciel",
    }

    @property
    def libelle_nature(self):
        return self.NATURES.get(self.nature, "Alerte")
