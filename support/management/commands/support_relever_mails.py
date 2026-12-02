from django.core.management.base import BaseCommand

from support.courriel import relever


class Command(BaseCommand):
    help = "Relève la boîte du support (IMAP) et crée ou complète les tickets."

    def handle(self, *args, **options):
        self.stdout.write(f"{relever()} mail(s) traité(s)")
