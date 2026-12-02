"""Connecteur Pax8 : API partenaire simulée (aucun appel réseau)."""
import os
from decimal import Decimal
from unittest import mock

from django.contrib.auth.models import User
from django.core.cache import cache
from django.test import TestCase

from clients.models import Client
from integrations.base import Connecteur, ErreurConnecteur
from integrations.execution import lancer, tester
from integrations.models import Integration, LienExterne
from integrations.registre import connecteur
from integrations_pax8.models import AbonnementPax8

PRODUIT = "aaaaaaaa-0000-0000-0000-000000000001"


def faux_pax8(appels, expire=None):
    def requete(self, methode, url, **kw):
        appels.append((methode, url, kw))
        chemin = url.replace("https://api.pax8.com/v1", "")
        if chemin == "/token":
            return {"access_token": f"jeton-{len(appels)}", "expires_in": 86400}
        if expire and expire.pop():
            raise ErreurConnecteur("Pax8 refuse l'accès (401) : clé ou droits à vérifier.")
        if chemin == "/companies":
            return {"content": [{"id": "soc-1", "name": "Menuiserie Duval", "externalId": "CU2612-0009",
                                 "address": {"city": "Valence"}, "status": "Active"},
                                {"id": "soc-2", "name": "Boulangerie Rival", "status": "Active"}],
                    "page": {"totalPages": 1, "totalElements": 2, "number": 0}}
        if chemin == "/subscriptions":
            return {"content": [
                {"id": "ab-1", "companyId": "soc-1", "productId": PRODUIT, "quantity": 12, "status": "Active",
                 "billingTerm": "Monthly", "price": 12.5, "partnerCost": 10.2, "currencyCode": "EUR",
                 "startDate": "2026-01-01", "commitmentTerm": {"endDate": "2027-01-01T00:00:00Z"}},
                {"id": "ab-2", "companyId": "soc-2", "productId": PRODUIT, "quantity": 3, "status": "Cancelled",
                 "billingTerm": "Annual", "productName": "Microsoft 365 Business Basic"}],
                "page": {"totalPages": 1}}
        if chemin == f"/products/{PRODUIT}":
            return {"id": PRODUIT, "name": "Microsoft 365 Business Premium"}
        if chemin == f"/products/{PRODUIT}/pricing":
            return {"content": [
                {"billingTerm": "Monthly", "commitmentTerm": "Annual", "unitOfMeasurement": "User",
                 "rates": [{"partnerBuyRate": 18.7, "suggestedRetailPrice": 22, "startQuantityRange": 1}]},
                {"billingTerm": "Annual", "rates": [{"partnerBuyRate": 200, "startQuantityRange": 1}]}]}
        if chemin == "/products":
            return {"content": [{"id": PRODUIT, "name": "Microsoft 365 Business Premium", "vendorName": "Microsoft",
                                 "sku": "CFQ7TTC0LCHC", "requiresCommitment": True}],
                    "page": {"totalPages": 3, "totalElements": 61, "number": 0}}
        raise AssertionError(url)
    return requete


@mock.patch.dict(os.environ, {"INTEGRATION_PAX8_SECRET": "secret-de-test"})
class Pax8Tests(TestCase):
    def setUp(self):
        cache.clear()
        Integration.objects.create(code="pax8", active=True, reglages={"client_id": "id-psa"})
        self.admin = User.objects.create_user("admin", password="x", is_staff=True, is_superuser=True)
        self.client.force_login(self.admin)
        self.c = Client.objects.create(nom="Menuiserie Duval", statut="client")
        Client.objects.filter(pk=self.c.pk).update(code_client="CU2612-0009")
        self.appels = []
        self.faux = mock.patch.object(Connecteur, "requete", faux_pax8(self.appels))
        self.faux.start()
        self.addCleanup(self.faux.stop)

    def test_jeton_en_cache_et_secret(self):
        ok, message = tester(connecteur("pax8"))
        self.assertTrue(ok, message)
        self.assertIn("2 société(s)", message)
        jeton = self.appels[0]
        self.assertEqual(jeton[1], "https://api.pax8.com/v1/token")
        self.assertEqual(jeton[2]["json_corps"]["client_secret"], "secret-de-test")
        self.assertEqual(jeton[2]["json_corps"]["audience"], "https://api.pax8.com")
        connecteur("pax8").appel("/companies")
        self.assertEqual(sum(1 for a in self.appels if a[1].endswith("/token")), 1)

    def test_jeton_expire_renouvele_une_fois(self):
        self.faux.stop()
        appels = []
        with mock.patch.object(Connecteur, "requete", faux_pax8(appels, expire=[True])):
            connecteur("pax8").appel("/companies")
        self.assertEqual(sum(1 for a in appels if a[1].endswith("/token")), 2)
        self.faux.start()

    def test_societes_puis_abonnements(self):
        self.assertEqual(lancer(connecteur("pax8"), "societes").statut, "ok")
        liens = LienExterne.objects.filter(integration="pax8", genre="client")
        self.assertEqual(liens.get(id_externe="soc-1").client, self.c)
        self.assertIsNone(liens.get(id_externe="soc-2").client)
        self.assertEqual(lancer(connecteur("pax8"), "abonnements").statut, "ok")
        a = AbonnementPax8.objects.get(id_externe="ab-1")
        self.assertEqual((a.client, a.produit, a.quantite, a.cout), (self.c, "Microsoft 365 Business Premium", 12,
                                                                    Decimal("10.20")))
        self.assertEqual(str(a.fin_engagement), "2027-01-01")
        self.assertIsNone(AbonnementPax8.objects.get(id_externe="ab-2").client)
        r = self.client.get(f"/clients/{self.c.pk}/")
        self.assertContains(r, "Abonnements Pax8")
        self.assertContains(r, "Microsoft 365 Business Premium")
        self.assertContains(r, "122,40")
        r = self.client.get("/integrations/pax8/abonnements/?vue=tous")
        self.assertContains(r, "Résilié")
        # Rattacher la seconde société rattache ses abonnements.
        autre = Client.objects.create(nom="Boulangerie Rival")
        soc2 = liens.get(id_externe="soc-2")
        self.client.post(f"/integrations/pax8/societes/{soc2.pk}/rattacher/", {"client": autre.pk})
        self.assertEqual(AbonnementPax8.objects.get(id_externe="ab-2").client, autre)
        self.assertContains(self.client.get("/integrations/pax8/societes/"), "Boulangerie Rival")

    def test_abonnement_disparu_retire(self):
        AbonnementPax8.objects.create(id_externe="vieux", societe_externe="soc-1", produit="Ancien")
        lancer(connecteur("pax8"), "abonnements")
        self.assertFalse(AbonnementPax8.objects.filter(id_externe="vieux").exists())

    def test_catalogue_et_prix(self):
        self.assertNotContains(self.client.get("/integrations/pax8/"), "Business Premium")
        r = self.client.get("/integrations/pax8/?q=365")
        self.assertContains(r, "Microsoft 365 Business Premium")
        self.assertContains(r, "Page 1 sur 3")
        self.assertEqual(self.appels[-1][2]["params"]["search"], "365")
        r = self.client.get(f"/integrations/pax8/produits/{PRODUIT}/prix/?nom=M365")
        self.assertContains(r, "18,70")
        self.assertContains(r, "22,00")
        self.assertContains(r, "240,00")  # 200 × 1,2 : pas de prix public, vente calculée
        self.assertContains(r, "calculé")
        self.assertEqual(self.client.get("/integrations/pax8/produits/..%2Fcompanies/prix/").status_code, 404)

    def test_module_produits(self):
        u = User.objects.create_user("jp", password="x", is_staff=True)
        self.client.force_login(u)
        self.assertEqual(self.client.get("/integrations/pax8/").status_code, 403)
