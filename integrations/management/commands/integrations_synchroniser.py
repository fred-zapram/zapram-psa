"""Tâche planifiée unique (*/5 * * * *) : synchros dues de tous les connecteurs activés."""
from django.core.management.base import BaseCommand, CommandError

from integrations.execution import a_lancer, lancer
from integrations.registre import actifs, classe
from django.utils.translation import gettext as _, gettext_lazy


class Command(BaseCommand):
    help = gettext_lazy("Lance les synchronisations dues des connecteurs activés (ou une synchro précise).")

    def add_arguments(self, parser):
        parser.add_argument("code", nargs="?", help=_("Connecteur (par défaut : tous les connecteurs activés)"))
        parser.add_argument("--action", help=_("Synchro à lancer maintenant, même si elle n'est pas due"))

    def handle(self, code=None, action=None, **options):
        if code:
            if classe(code) is None:
                raise CommandError((_("Connecteur inconnu : %(code)s") % {"code": code}))
            connecteurs = [c for c in actifs() if c.code == code]
            if not connecteurs:
                raise CommandError((_("%(code)s est désactivé.") % {"code": code}))
        else:
            if action:
                raise CommandError(_("--action demande un connecteur."))
            connecteurs = actifs()
        for c in connecteurs:
            for a in ([action] if action else a_lancer(c)):
                j = lancer(c, a, origine="manuel" if action else "planifie")
                self.stdout.write(f"{c.code}/{a} : {j.get_statut_display()} : {j.message}")
