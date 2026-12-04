"""Une option cochée dans l'assistant compte comme une option de PSA_OPTIONS, pour tous les modules."""
from django.test import TestCase, override_settings

from installation.models import Installation
from installation.options import option_active


@override_settings(PSA_OPTIONS=frozenset())
class OptionsAssistantTests(TestCase):
    def cocher(self, *codes):
        i = Installation.obtenir()
        i.options = list(codes)
        i.save()

    def test_aucune_par_defaut(self):
        self.assertFalse(option_active("achats_stock"))

    def test_case_cochee_vue_par_tous_les_modules(self):
        from droits.modules import option_active as droits
        from facturation.models import option_active as facturation
        from integrations_pennylane import finance
        self.cocher("achats_stock", "contrats_recurrents", "pennylane")
        self.assertTrue(droits("achats_stock"))
        self.assertTrue(facturation("contrats_recurrents"))
        self.assertTrue(finance.option_active())
        self.assertFalse(facturation("controle_parc"))

    @override_settings(PSA_OPTIONS=frozenset({"Reprise_Dolibarr"}))
    def test_environnement_sans_casse(self):
        self.assertTrue(option_active("reprise_dolibarr"))

    def test_choix_relus_apres_enregistrement_pendant_une_requete(self):
        from django.core.signals import request_finished, request_started
        request_started.send(sender=None)
        try:
            self.assertFalse(option_active("achats_stock"))
            self.cocher("achats_stock")
            self.assertTrue(option_active("achats_stock"))
        finally:
            request_finished.send(sender=None)
