"""Reprise des données d'un Dolibarr (tiers, contacts, contrats, produits). Voir importation/dolibarr.py.

Sans --appliquer, la commande simule : tout est calculé puis annulé, et le rapport dit ce qui
serait créé, complété ou ignoré. La clé d'API se lit dans PSA_DOLIBARR_CLE (ou le fichier
désigné par PSA_DOLIBARR_CLE_FILE), jamais en argument : elle resterait dans l'historique du shell.

    # 1. Copie des données de Dolibarr dans un dossier (lecture seule côté Dolibarr)
    python manage.py importer_dolibarr --api https://erp.exemple.fr --sauvegarder /srv/reprise
    # 2. Simulation sur cette copie, autant de fois que nécessaire
    python manage.py importer_dolibarr --dossier /srv/reprise
    # 3. Reprise réelle
    python manage.py importer_dolibarr --dossier /srv/reprise --appliquer
"""
import csv
import os

from django.contrib.auth import get_user_model
from django.core.management.base import BaseCommand, CommandError

from clients.models import Contrat
from importation import dolibarr

ACTIONS = (("cree", "créés"), ("complete", "complétés"), ("inchange", "inchangés"), ("ignore", "ignorés"),
           ("erreur", "en erreur"))


class Command(BaseCommand):
    help = "Reprend les données d'un Dolibarr : clients, contacts, contrats et produits (simulation par défaut)."

    def add_arguments(self, parser):
        source = parser.add_mutually_exclusive_group(required=True)
        source.add_argument("--api", metavar="URL", help="Adresse de Dolibarr (clé : PSA_DOLIBARR_CLE).")
        source.add_argument("--dossier", metavar="DOSSIER", help="Dossier de fichiers JSON (voir --sauvegarder).")
        parser.add_argument("--sauvegarder", metavar="DOSSIER",
                            help="Avec --api : enregistre seulement les données lues, sans rien importer.")
        parser.add_argument("--appliquer", action="store_true", help="Écrit vraiment en base (sinon simulation).")
        parser.add_argument("--elements", default=",".join(dolibarr.ELEMENTS),
                            help=f"Éléments à reprendre, parmi {', '.join(dolibarr.ELEMENTS)} (tous par défaut).")
        parser.add_argument("--type-contrat", default=Contrat.Type.MAINTENANCE, choices=Contrat.Type.values,
                            help="Type donné aux contrats repris (maintenance par défaut).")
        parser.add_argument("--nouveaux-codes", action="store_true",
                            help="Attribue de nouveaux codes clients au lieu de garder ceux de Dolibarr.")
        parser.add_argument("--responsable", metavar="IDENTIFIANT",
                            help="Utilisateur du PSA désigné responsable des clients créés.")
        parser.add_argument("--rapport", metavar="FICHIER.csv", help="Écrit le rapport détaillé dans un CSV.")
        parser.add_argument("--detail", action="store_true", help="Affiche chaque fiche, pas seulement les problèmes.")

    def handle(self, *args, **options):
        elements = [e.strip() for e in options["elements"].split(",") if e.strip()]
        inconnus = set(elements) - set(dolibarr.ELEMENTS)
        if inconnus:
            raise CommandError(f"Éléments inconnus : {', '.join(sorted(inconnus))}.")
        try:
            if options["api"]:
                source = dolibarr.SourceApi(options["api"], os.environ.get("PSA_DOLIBARR_CLE", "").strip())
            else:
                source = dolibarr.SourceDossier(options["dossier"])
            if options["sauvegarder"]:
                if not options["api"]:
                    raise CommandError("--sauvegarder va avec --api.")
                compte = dolibarr.sauvegarder(source, options["sauvegarder"])
                for ressource, n in compte.items():
                    self.stdout.write(f"{ressource} : {n} fiche(s)")
                self.stdout.write(self.style.SUCCESS(f"Données enregistrées dans {options['sauvegarder']}."))
                return
            responsable = None
            if options["responsable"]:
                responsable = get_user_model().objects.filter(username=options["responsable"]).first()
                if responsable is None:
                    raise CommandError(f"Utilisateur « {options['responsable']} » introuvable.")
            reprise = dolibarr.Reprise(source, type_contrat=options["type_contrat"],
                                       garder_codes=not options["nouveaux_codes"], elements=elements,
                                       responsable=responsable)
            rapport = reprise.lancer(appliquer=options["appliquer"])
        except dolibarr.SourceIllisible as e:
            raise CommandError(str(e)) from e
        self._afficher(rapport, elements, options)

    def _afficher(self, rapport, elements, options):
        appliquer = options["appliquer"]
        self.stdout.write(self.style.MIGRATE_HEADING(
            "Reprise Dolibarr : " + ("écrite en base" if appliquer else "SIMULATION, rien n'est écrit")))
        for element in elements:
            compte = rapport.compte[element]
            morceaux = [f"{compte[a]} {libelle}" for a, libelle in ACTIONS if compte[a]]
            self.stdout.write(f"  {element:9} {', '.join(morceaux) or 'rien'}")
        lignes = rapport.lignes if options["detail"] else rapport.problemes()
        if lignes:
            self.stdout.write("")
        for element, action, titre, message in lignes:
            texte = f"  [{element}] {action:8} {titre}" + (f" : {message}" if message else "")
            self.stdout.write(self.style.ERROR(texte) if action == "erreur" else texte)
        if options["rapport"]:
            with open(options["rapport"], "w", newline="", encoding="utf-8-sig") as f:
                ecrivain = csv.writer(f, delimiter=";")
                ecrivain.writerow(["Élément", "Action", "Fiche", "Message"])
                ecrivain.writerows(rapport.lignes)
            self.stdout.write(f"Rapport détaillé : {options['rapport']}")
        if not appliquer:
            self.stdout.write(self.style.WARNING("Simulation : relancez avec --appliquer pour écrire."))
