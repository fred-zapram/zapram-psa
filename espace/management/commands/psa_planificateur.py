"""Tâches planifiées du PSA, pour une installation sans cron (Docker Compose, VM).

    python manage.py psa_planificateur            # boucle sans fin (service « taches » du compose)
    python manage.py psa_planificateur --une-fois # lance chaque tâche une fois puis s'arrête

Chaque tâche tourne dans ce même processus, l'une après l'autre ; une tâche en échec est
journalisée et retentée à l'échéance suivante. PSA_TACHES_DESACTIVEES (liste séparée par des
virgules) en retire. Avec les tâches planifiées de Coolify ou cron, on peut à la place planifier les commandes une à une.
"""
import logging
import os
import signal
import time

from django.core.management import call_command
from django.core.management.base import BaseCommand, CommandError
from django.db import close_old_connections

log = logging.getLogger(__name__)

# (commande, intervalle en secondes)
TACHES = (
    ("support_relever_mails", 2 * 60),
    ("integrations_synchroniser", 5 * 60),
    ("support_automatismes", 15 * 60),
    ("droits_synchroniser", 60 * 60),
)


def taches_actives():
    retirees = {t.strip() for t in os.environ.get("PSA_TACHES_DESACTIVEES", "").split(",") if t.strip()}
    return [(nom, intervalle) for nom, intervalle in TACHES if nom not in retirees]


class Command(BaseCommand):
    help = "Lance les tâches planifiées du PSA (relève des mails, intégrations, automatismes, droits)."

    def add_arguments(self, parser):
        parser.add_argument("--une-fois", action="store_true", help="Lancer chaque tâche une fois puis s'arrêter.")

    def handle(self, *args, une_fois=False, **options):
        self.arret = False
        signal.signal(signal.SIGTERM, self._arreter)
        taches = taches_actives()
        prochaine = {nom: 0.0 for nom, _ in taches}
        self.stdout.write("Tâches planifiées : " + ", ".join(f"{n} ({i // 60} min)" for n, i in taches))
        while not self.arret:
            for nom, intervalle in taches:
                if self.arret or time.monotonic() < prochaine[nom]:
                    continue
                prochaine[nom] = time.monotonic() + intervalle
                self.lancer(nom)
            if une_fois:
                return
            time.sleep(5)

    def lancer(self, nom):
        close_old_connections()
        debut = time.monotonic()
        try:
            call_command(nom, stdout=self.stdout, stderr=self.stderr)
        except CommandError as e:  # tâche pas encore réglée : une ligne suffit, sans pile d'appels
            self.stderr.write(f"{nom} : {e}")
        except Exception:  # noqa: BLE001 — une tâche en échec ne doit pas arrêter les autres
            log.exception("Tâche %s en échec", nom)
            self.stderr.write(f"{nom} : échec, nouvel essai à la prochaine échéance.")
        else:
            self.stdout.write(f"{nom} : terminé en {time.monotonic() - debut:.1f} s")
        finally:
            close_old_connections()

    def _arreter(self, *_):
        self.arret = True
