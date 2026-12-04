from django.core.management.base import BaseCommand

from support.courriel import relever
from django.utils.translation import gettext as _, gettext_lazy


class Command(BaseCommand):
    help = gettext_lazy("Relève la boîte du support (IMAP) et crée ou complète les tickets.")

    def handle(self, *args, **options):
        self.stdout.write((_("%(relever)s mail(s) traité(s)") % {"relever": relever()}))
