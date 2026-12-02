"""Préfixes de tickets : l'actuel et les anciens déclarés par SUPPORT_PREFIXES_ANCIENS."""
from django.test import SimpleTestCase

from support.models import PREFIXES_RECONNUS, REF_TICKET, numero_de_reference


class PrefixesTests(SimpleTestCase):
    def test_ancien_prefixe_declare_reconnu(self):
        # config/env_tests.py déclare SUPPORT_PREFIXES_ANCIENS=ZAP
        self.assertEqual(PREFIXES_RECONNUS, ("ASK", "ZAP"))
        self.assertEqual(numero_de_reference("zap-42"), 42)
        self.assertEqual(REF_TICKET.search("RE: [ASK-0007] Wi-Fi").group(1), "0007")
