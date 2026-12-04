from django.core.management.base import BaseCommand, CommandError

from droits.synchro import ErreurAuthentik, synchroniser
from django.utils.translation import gettext_lazy as _


class Command(BaseCommand):
    help = _("Relit les groupes Authentik et leurs membres (à planifier si besoin).")

    def handle(self, *args, **options):
        try:
            self.stdout.write(synchroniser())
        except ErreurAuthentik as e:
            raise CommandError(str(e)) from e
