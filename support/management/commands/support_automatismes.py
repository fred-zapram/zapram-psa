from django.core.management.base import BaseCommand

from support.automatismes import lancer
from django.utils.translation import gettext as _, gettext_lazy


class Command(BaseCommand):
    help = gettext_lazy("Relances clients, fermetures automatiques, alertes SLA (toutes les 15 minutes).")

    def handle(self, *args, **options):
        r = lancer()
        self.stdout.write((_("%(valeur)s relance(s), %(valeur2)s fermeture(s), %(valeur3)s alerte(s) SLA") % {"valeur": r['relances'], "valeur2": r['fermetures'], "valeur3": r['alertes']}))
