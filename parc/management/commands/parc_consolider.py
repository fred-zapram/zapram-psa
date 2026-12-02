from django.core.management.base import BaseCommand

from parc.services import consolider


class Command(BaseCommand):
    help = "Relit les appareils remontés par les outils (Mosyle, Jamf, Datto, Intune) et met à jour le parc des clients."

    def handle(self, *args, **options):
        bilan = consolider()
        self.stdout.write(f"Parc consolidé : {bilan['ajoutes']} ajouté(s), {bilan['revenus']} revenu(s), "
                          f"{bilan['retires']} retiré(s).")
