from django.core.management.base import BaseCommand, CommandError

from droits.synchro import ErreurAuthentik, synchroniser


class Command(BaseCommand):
    help = "Relit les groupes Authentik et leurs membres (à planifier si besoin)."

    def handle(self, *args, **options):
        try:
            self.stdout.write(synchroniser())
        except ErreurAuthentik as e:
            raise CommandError(str(e)) from e
