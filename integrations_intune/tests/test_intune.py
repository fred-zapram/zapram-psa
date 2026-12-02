"""Connecteur Intune : Microsoft Graph simulé (aucun appel réseau)."""
import os
from unittest import mock

from django.contrib.auth.models import User
from django.test import TestCase

from clients.models import Client
from integrations.base import Connecteur, ErreurConnecteur
from integrations.execution import lancer, tester
from integrations.models import Integration
from integrations.registre import connecteur
from integrations_intune.models import AppareilIntune, locataires

LOCATAIRE = "11111111-2222-3333-4444-555555555555"


def appareil(uid, nom, **autres):
    return {"id": uid, "deviceName": nom, "operatingSystem": "Windows", "osVersion": "10.0.26100",
            "manufacturer": "Dell", "model": "Latitude 5440", "serialNumber": "ABC123",
            "userDisplayName": "Sophie Duval", "userPrincipalName": "sophie@duval.fr",
            "complianceState": "compliant", "isEncrypted": True, "lastSyncDateTime": "2026-12-01T08:00:00Z", **autres}


class FauxGraph:
    def __init__(self, pages, refus=False):
        self.pages, self.refus, self.appels = list(pages), refus, []

    def __call__(self, methode, url, **kw):
        self.appels.append((methode, url, kw))
        if "oauth2/v2.0/token" in url:
            if self.refus:
                raise ErreurConnecteur("Microsoft Intune refuse l'accès (401)")
            return {"access_token": "jeton-graph"}
        return self.pages.pop(0)


@mock.patch.dict(os.environ, {"INTEGRATION_INTUNE_SECRET": "secret-de-test"})
class IntuneTests(TestCase):
    def setUp(self):
        Integration.objects.create(code="intune", active=True, reglages={"client_id": "app-psa"})
        self.admin = User.objects.create_user("admin", password="x", is_staff=True, is_superuser=True)
        self.client.force_login(self.admin)
        self.c = Client.objects.create(nom="Menuiserie Duval", statut="client")

    def ajouter(self):
        return self.client.post("/integrations/intune/ajouter/", {"client": self.c.pk, "locataire": LOCATAIRE})

    def test_locataire_et_consentement(self):
        r = self.client.post("/integrations/intune/ajouter/", {"client": self.c.pk, "locataire": "pas un id"},
                             follow=True)
        self.assertContains(r, "illisible")
        self.ajouter()
        self.assertEqual(locataires().get().client, self.c)
        r = self.client.get("/integrations/intune/")
        self.assertContains(r, f"login.microsoftonline.com/{LOCATAIRE}/adminconsent?client_id=app-psa")
        autre = Client.objects.create(nom="Autre")
        r = self.client.post("/integrations/intune/ajouter/", {"client": autre.pk, "locataire": LOCATAIRE}, follow=True)
        self.assertContains(r, "déjà rattaché")

    def test_synchro_pagination_et_retrait(self):
        self.ajouter()
        AppareilIntune.objects.create(uid="ancien", locataire=locataires().get(), nom="Disparu")
        faux = FauxGraph([{"value": [appareil("a1", "PC-SOPHIE")], "@odata.nextLink": "https://graph.microsoft.com/suite"},
                          {"value": [appareil("a2", "MAC-MARC", operatingSystem="macOS", complianceState="noncompliant",
                                              isEncrypted=False, lastSyncDateTime="0001-01-01T00:00:00Z")]}])
        with mock.patch.object(Connecteur, "requete", side_effect=faux):
            journal = lancer(connecteur("intune"), "appareils")
        self.assertEqual(journal.statut, "ok")
        self.assertEqual(set(AppareilIntune.objects.values_list("uid", flat=True)), {"a1", "a2"})
        jeton = faux.appels[0]
        self.assertIn(f"/{LOCATAIRE}/oauth2/v2.0/token", jeton[1])
        self.assertEqual(jeton[2]["donnees"]["client_secret"], "secret-de-test")
        self.assertEqual(faux.appels[2][1], "https://graph.microsoft.com/suite")
        a2 = AppareilIntune.objects.get(uid="a2")
        self.assertEqual(a2.conformite_affichee, ("alerte", "Non conforme"))
        self.assertIsNone(a2.dernier_contact)
        r = self.client.get(f"/clients/{self.c.pk}/")
        self.assertContains(r, "PC-SOPHIE")
        self.assertContains(r, "Non conforme")
        self.assertContains(r, "non chiffré")

    def test_locataire_en_echec_n_arrete_pas(self):
        self.ajouter()
        with mock.patch.object(Connecteur, "requete", side_effect=FauxGraph([], refus=True)):
            journal = lancer(connecteur("intune"), "appareils")
        self.assertNotEqual(journal.statut, "ok")
        self.assertIn("refuse", locataires().get().donnees["erreur"])
        self.assertContains(self.client.get(f"/clients/{self.c.pk}/"), "Dernière synchronisation en échec")

    def test_test_de_connexion(self):
        ok, message = tester(connecteur("intune"))
        self.assertFalse(ok)
        self.assertIn("Aucun locataire", message)
        self.ajouter()
        with mock.patch.object(Connecteur, "requete", side_effect=FauxGraph([{"value": [appareil("a1", "PC")]}])):
            ok, message = tester(connecteur("intune"))
        self.assertTrue(ok, message)

    def test_sans_locataire_pas_de_panneau(self):
        self.assertNotContains(self.client.get(f"/clients/{self.c.pk}/"), "Intune")

    def test_secret_absent(self):
        with mock.patch.dict(os.environ, {"INTEGRATION_INTUNE_SECRET": ""}):
            self.assertIn("Secret client de l'application", connecteur("intune").manquants())
