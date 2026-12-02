"""Connecteur Jamf Pro : API simulée (aucun appel réseau)."""
import os
from unittest import mock

from django.contrib.auth.models import User
from django.test import TestCase

from clients.models import Client
from integrations.base import Connecteur
from integrations.execution import lancer, tester
from integrations.models import Integration
from integrations.registre import connecteur
from integrations_jamf.models import AppareilJamf, sites


def faux_jamf(appels):
    def requete(self, methode, url, **kw):
        appels.append((methode, url, kw))
        if url.endswith("/api/oauth/token"):
            return {"access_token": "jeton-jamf"}
        if url.endswith("/api/v1/jamf-pro-version"):
            return {"version": "11.9.0"}
        if url.endswith("/api/v1/sites"):
            return [{"id": "1", "name": "Duval CU2612-0009"}, {"id": "2", "name": "Sans code"}]
        if url.endswith("/api/v1/computers-inventory"):
            return {"totalCount": 1, "results": [{
                "id": "10", "general": {"name": "MacBook de Sophie", "site": {"id": "1"},
                                        "lastContactTime": "2026-12-01T08:00:00Z"},
                "hardware": {"model": "MacBook Air M3", "serialNumber": "C02XYZ"},
                "operatingSystem": {"name": "macOS", "version": "15.1"},
                "userAndLocation": {"realname": "Sophie Duval", "email": "sophie@duval.fr"}}]}
        if url.endswith("/api/v2/mobile-devices/detail"):
            return {"totalCount": 1, "results": [{
                "mobileDeviceId": "20", "deviceType": "iOS",
                "general": {"displayName": "iPhone de Marc", "siteId": "2", "osVersion": "18.1"},
                "hardware": {"model": "iPhone 15", "serialNumber": "F2LXYZ"},
                "userAndLocation": {"realName": "Marc Duval"}}]}
        raise AssertionError(url)
    return requete


@mock.patch.dict(os.environ, {"INTEGRATION_JAMF_SECRET": "secret-de-test"})
class JamfTests(TestCase):
    def setUp(self):
        Integration.objects.create(code="jamf", active=True,
                                   reglages={"url": "https://exemple.jamfcloud.com/", "client_id": "api-psa"})
        self.admin = User.objects.create_user("admin", password="x", is_staff=True, is_superuser=True)
        self.client.force_login(self.admin)
        self.c = Client.objects.create(nom="Menuiserie Duval", statut="client")
        Client.objects.filter(pk=self.c.pk).update(code_client="CU2612-0009")

    def synchroniser(self):
        self.appels = []
        with mock.patch.object(Connecteur, "requete", faux_jamf(self.appels)):
            return lancer(connecteur("jamf"), "appareils")

    def test_synchro_et_rattachement_par_code(self):
        journal = self.synchroniser()
        self.assertEqual(journal.statut, "ok", journal.message)
        self.assertEqual(self.appels[0][1], "https://exemple.jamfcloud.com/api/oauth/token")
        self.assertEqual(self.appels[0][2]["donnees"]["client_secret"], "secret-de-test")
        self.assertEqual(sites().get(id_externe="1").client, self.c)
        self.assertIsNone(sites().get(id_externe="2").client)
        mac = AppareilJamf.objects.get(uid="c-10")
        self.assertEqual((mac.nom, mac.systeme, mac.site.client), ("MacBook de Sophie", "macOS 15.1", self.c))
        self.assertEqual(AppareilJamf.objects.get(uid="m-20").type, "mobile")
        r = self.client.get(f"/clients/{self.c.pk}/")
        self.assertContains(r, "MacBook de Sophie")
        self.assertNotContains(r, "iPhone de Marc")

    def test_rattachement_manuel_garde(self):
        self.synchroniser()
        s2 = sites().get(id_externe="2")
        r = self.client.post(f"/integrations/jamf/{s2.pk}/client/", {"client": self.c.pk})
        self.assertRedirects(r, "/integrations/jamf/", fetch_redirect_response=False)
        self.synchroniser()
        s2.refresh_from_db()
        self.assertEqual(s2.client, self.c)
        self.assertContains(self.client.get(f"/clients/{self.c.pk}/"), "iPhone de Marc")
        self.assertContains(self.client.get("/integrations/jamf/"), "Sans code")

    def test_appareil_disparu_retire(self):
        self.synchroniser()
        AppareilJamf.objects.create(uid="c-99", type="ordinateur", nom="Vieux Mac")
        self.synchroniser()
        self.assertFalse(AppareilJamf.objects.filter(uid="c-99").exists())

    def test_test_de_connexion(self):
        with mock.patch.object(Connecteur, "requete", faux_jamf([])):
            ok, message = tester(connecteur("jamf"))
        self.assertTrue(ok)
        self.assertIn("Jamf Pro 11.9.0 (2 site(s))", message)
