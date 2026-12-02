"""Réglages neutres par défaut et contrôles de configuration."""
from django.test import SimpleTestCase, override_settings

from comptes.checks import configuration_obligatoire, configuration_recommandee


class ControlesTests(SimpleTestCase):
    @override_settings(DEBUG=False, ALLOWED_HOSTS=[])
    def test_production_sans_nom_public_refusee(self):
        self.assertEqual([e.id for e in configuration_obligatoire(None)], ["psa.E001"])

    @override_settings(DEBUG=False, ALLOWED_HOSTS=["psa.example.com"])
    def test_production_avec_nom_public(self):
        self.assertEqual(configuration_obligatoire(None), [])

    @override_settings(OIDC_ACTIVE=True, OIDC_OP_JWKS_ENDPOINT="/jwks/")
    def test_oidc_sans_adresse(self):
        self.assertIn("psa.E002", [e.id for e in configuration_obligatoire(None)])

    @override_settings(PSA_SOCIETE_NOM="Mon entreprise", SUPPORT_EMAIL="")
    def test_avertissement_de_deploiement(self):
        (avertissement,) = configuration_recommandee(None)
        self.assertIn("PSA_SOCIETE_NOM", avertissement.msg)
        self.assertIn("SUPPORT_EMAIL", avertissement.msg)
