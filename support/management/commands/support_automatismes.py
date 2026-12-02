from django.core.management.base import BaseCommand

from support.automatismes import lancer


class Command(BaseCommand):
    help = "Relances clients, fermetures automatiques, alertes SLA (toutes les 15 minutes)."

    def handle(self, *args, **options):
        r = lancer()
        self.stdout.write(f"{r['relances']} relance(s), {r['fermetures']} fermeture(s), {r['alertes']} alerte(s) SLA")
