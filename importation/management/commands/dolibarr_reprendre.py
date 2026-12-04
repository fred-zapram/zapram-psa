"""Reprise des données d'un Dolibarr, à lancer une fois (option reprise_dolibarr). Voir importation/dolibarr.py.

    # 1. Archive de Dolibarr (lecture seule), à garder :
    python manage.py dolibarr_reprendre --url https://erp.exemple.fr --exporter /chemin/export-dolibarr
    # 2. Essai à blanc sur l'archive : rapport complet, rien n'est écrit
    python manage.py dolibarr_reprendre --dossier /chemin/export-dolibarr --parc parc.csv
    # 3. Reprise réelle
    python manage.py dolibarr_reprendre --dossier /chemin/export-dolibarr --parc parc.csv --appliquer

La clé d'API se lit dans le secret PSA_DOLIBARR_CLE_API (jamais en argument : elle resterait dans
l'historique du shell), l'adresse dans --url ou PSA_DOLIBARR_URL.
"""
import os
from pathlib import Path

from django.core.management.base import BaseCommand, CommandError

from clients.models import Contrat
from importation import dolibarr
from importation.moteur import FichierIllisible
from installation.options import option_active

LIBELLES = {"crees": "créés", "completes": "complétés", "inchanges": "inchangés", "ignores": "ignorés",
            "erreurs": "en erreur"}


class Command(BaseCommand):
    help = "Reprend les produits, clients, contacts, contrats et le parc d'un Dolibarr (essai à blanc sans --appliquer)."

    def add_arguments(self, parser):
        source = parser.add_mutually_exclusive_group()
        source.add_argument("--url", help="Adresse de Dolibarr (défaut : PSA_DOLIBARR_URL).")
        source.add_argument("--dossier", help="Dossier d'un export JSON fait avec --exporter.")
        parser.add_argument("--exporter", metavar="DOSSIER",
                            help="Enregistre les données lues dans l'API en JSON dans DOSSIER, sans rien reprendre.")
        parser.add_argument("--parc", metavar="CSV", help="CSV du parc (colonnes tiers, type, nom, modèle, n° de série…).")
        parser.add_argument("--appliquer", action="store_true", help="Écrit vraiment ; sans lui, rien n'est enregistré.")
        parser.add_argument("--mettre-a-jour", action="store_true",
                            help="Remplace les champs déjà remplis dans le PSA (défaut : ne complète que les vides).")
        parser.add_argument("--nouveaux-codes", action="store_true",
                            help="Attribue de nouveaux codes clients au lieu de garder les codes Dolibarr CUAAMM-XXXX.")
        parser.add_argument("--rapport", metavar="CSV", help="Enregistre le rapport détaillé (une ligne par objet).")
        parser.add_argument("--sans-prospects", action="store_true", help="Ne reprend que les tiers clients.")
        parser.add_argument("--type-contrat", default=Contrat.Type.MAINTENANCE, choices=Contrat.Type.values,
                            help="Type donné aux contrats repris (défaut : maintenance).")

    def handle(self, *args, **o):
        if not option_active(dolibarr.OPTION):
            raise CommandError("Option désactivée : cochez « Reprise d'un Dolibarr » dans l'assistant "
                               "d'installation, ou ajoutez reprise_dolibarr à PSA_OPTIONS.")
        try:
            if o["dossier"]:
                if o["exporter"]:
                    raise CommandError("--exporter lit l'API : utilisez-le avec --url, pas --dossier.")
                source = dolibarr.SourceDossier(o["dossier"])
            else:
                url = o["url"] or os.environ.get("PSA_DOLIBARR_URL", "")
                if not url:
                    raise CommandError("Indiquez --url, --dossier ou PSA_DOLIBARR_URL.")
                source = dolibarr.SourceApi(url, os.environ.get("PSA_DOLIBARR_CLE_API", ""))
            if o["exporter"]:
                comptes = dolibarr.exporter(source, o["exporter"])
                for ressource, n in comptes.items():
                    self.stdout.write(f"{ressource} : {n}")
                self.stdout.write(self.style.SUCCESS(f"Export enregistré dans {o['exporter']}."))
                return
            parc = None
            if o["parc"]:
                try:
                    parc = dolibarr.lire_parc(Path(o["parc"]).read_bytes())
                except OSError as e:
                    raise CommandError(f"CSV du parc illisible : {e.strerror}.")
                except FichierIllisible as e:
                    raise CommandError(f"CSV du parc : {e}")
            reprise = dolibarr.Reprise(source, mettre_a_jour=o["mettre_a_jour"], type_contrat=o["type_contrat"],
                                       prospects=not o["sans_prospects"], nouveaux_codes=o["nouveaux_codes"])
            rapport = reprise.lancer(appliquer=o["appliquer"], parc=parc)
        except dolibarr.ErreurDolibarr as e:
            raise CommandError(str(e))
        if o["rapport"]:
            Path(o["rapport"]).write_text(rapport.csv(), encoding="utf-8")
            self.stdout.write(f"Rapport détaillé : {o['rapport']}")
        for message in rapport.messages:
            self.stdout.write(f"  {message}")
        for ressource, compte in rapport.comptes.items():
            detail = ", ".join(f"{n} {LIBELLES[k]}" for k, n in compte.items() if n)
            self.stdout.write(f"{ressource} : {detail}")
        if o["appliquer"]:
            self.stdout.write(self.style.SUCCESS("Reprise enregistrée."))
        else:
            self.stdout.write(self.style.WARNING("Essai à blanc : rien n'a été enregistré (ajoutez --appliquer)."))
