from django.core.management.base import BaseCommand

from parc.services import consolider
from django.utils.translation import gettext as _, gettext_lazy


class Command(BaseCommand):
    help = gettext_lazy("Relit les appareils remontés par les outils (Mosyle, Jamf, Datto, Intune) et met à jour le parc des clients.")

    def handle(self, *args, **options):
        bilan = consolider()
        self.stdout.write((_("Parc consolidé : %(valeur)s ajouté(s), %(valeur2)s revenu(s), %(valeur3)s retiré(s).") % {"valeur": bilan['ajoutes'], "valeur2": bilan['revenus'], "valeur3": bilan['retires']}))
