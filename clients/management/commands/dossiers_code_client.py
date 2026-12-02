"""Renomme les dossiers Nextcloud des clients : <NOM> devient <code client>.

Sans option, la commande affiche seulement ce qu'elle ferait. Avec --appliquer,
elle déplace chaque dossier encore nommé d'après le client (WebDAV MOVE, sans
jamais écraser un dossier existant) et met à jour les pièces jointes du support
qui pointaient vers l'ancien chemin.

    python manage.py dossiers_code_client              # aperçu
    python manage.py dossiers_code_client --appliquer  # exécution
"""
import os
import shutil

from django.conf import settings
from django.core.management.base import BaseCommand
from django.db import transaction
from django.db.models import Value
from django.db.models.functions import Concat, Substr

from clients.models import Client
from support.models import PieceJointe
from support.stockage import NextcloudStorage


class DossiersLocaux:
    """Même interface que NextcloudStorage, dans MEDIA_ROOT (essai local, tests)."""

    def _chemin(self, nom):
        return os.path.join(settings.MEDIA_ROOT, nom.strip("/"))

    def dossier_existe(self, nom):
        return os.path.isdir(self._chemin(nom))

    def deplacer(self, source, destination):
        os.makedirs(os.path.dirname(self._chemin(destination)), exist_ok=True)
        shutil.move(self._chemin(source), self._chemin(destination))


class Command(BaseCommand):
    help = "Renomme les dossiers Nextcloud des clients d'après leur code client (CUAAMM-XXXX)."

    def add_arguments(self, parser):
        parser.add_argument("--appliquer", action="store_true", help="Effectue les déplacements.")

    def handle(self, *args, appliquer=False, **options):
        stockage = NextcloudStorage() if getattr(settings, "NEXTCLOUD_URL", "") else DossiersLocaux()
        racine = settings.NEXTCLOUD_RACINE_CLIENTS
        bilan = {"deplaces": 0, "absents": 0, "conflits": 0}
        for client in Client.objects.order_by("code_client"):
            nouveau = (client.dossier_nextcloud or f"{racine}/{client.code_client}/").strip("/")
            anciens = [f"{racine}/{n}" for n in dict.fromkeys([client.nom.upper(), client.nom.strip()])]
            ancien = next((a for a in anciens if a != nouveau and stockage.dossier_existe(a)), None)
            if ancien is None:
                bilan["absents"] += 1
                continue
            if stockage.dossier_existe(nouveau):
                bilan["conflits"] += 1
                self.stdout.write(self.style.WARNING(
                    f"{client.code_client} : « {ancien} » et « {nouveau} » existent tous les deux, à fusionner à la main."))
                continue
            self.stdout.write(f"{client.code_client} : « {ancien} » → « {nouveau} »")
            bilan["deplaces"] += 1
            if not appliquer:
                continue
            stockage.deplacer(ancien, nouveau)
            with transaction.atomic():
                PieceJointe.objects.filter(fichier__startswith=f"{ancien}/").update(
                    fichier=Concat(Value(f"{nouveau}/"), Substr("fichier", len(ancien) + 2)))
        verbe = "déplacé(s)" if appliquer else "à déplacer"
        self.stdout.write(self.style.SUCCESS(
            f"{bilan['deplaces']} dossier(s) {verbe}, {bilan['conflits']} conflit(s), "
            f"{bilan['absents']} client(s) sans ancien dossier."))
        if not appliquer and bilan["deplaces"]:
            self.stdout.write("Relancer avec --appliquer pour effectuer les déplacements.")
