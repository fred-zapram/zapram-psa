"""Connecteur Ingram Micro : réponses de l'API simulées (aucun appel réseau)."""
import copy
import os
from decimal import Decimal
from unittest import mock

from django.contrib.auth.models import User
from django.core.cache import cache
from django.test import TestCase

from clients.models import Client
from droits.models import GroupeAuthentik
from integrations.base import ErreurConnecteur
from integrations.execution import lancer, tester
from integrations.models import Integration, LienExterne
from integrations.registre import connecteur
from integrations_ingram.api import prix_dispo, suivis
from integrations_ingram.connecteur import Ingram
from integrations_ingram.models import CommandeIngram

ENV = {"INTEGRATION_INGRAM_CLIENT_ID": "id-test", "INTEGRATION_INGRAM_CLIENT_SECRET": "secret-test"}

CATALOGUE = {"recordsFound": 2, "pageSize": 25, "pageNumber": 1, "catalog": [
    {"ingramPartNumber": "8Q1234", "vendorPartNumber": "MX2E3FN/A", "vendorName": "APPLE",
     "description": "MacBook Air 13 M3", "category": "Ordinateurs", "subCategory": "Portables",
     "upcCode": "0195949", "discontinued": "false", "authorizedToPurchase": "true"},
    {"ingramPartNumber": "8Q9999", "vendorPartNumber": "OLD-1", "vendorName": "APPLE",
     "description": "Ancien modèle", "discontinued": "true", "authorizedToPurchase": "false"},
]}
PRIX = [
    {"ingramPartNumber": "8Q1234", "productStatusCode": "W",
     "pricing": {"currencyCode": "EUR", "customerPrice": 1049.9, "retailPrice": 1299},
     "availability": {"available": True, "totalAvailability": 17, "availabilityByWarehouse": [
         {"location": "Lyon", "warehouseId": "40", "quantityAvailable": 12},
         {"location": "Paris", "warehouseId": "41", "quantityAvailable": 5}]}},
    {"ingramPartNumber": "8Q9999", "productStatusCode": "E", "productStatusMessage": "Produit non autorisé",
     "pricing": {}, "availability": {"available": False, "totalAvailability": 0}},
]
COMMANDES = {"recordsFound": 3, "pageSize": 100, "pageNumber": 1, "orders": [
    {"ingramOrderNumber": "40-11111", "ingramOrderDate": "2026-11-20", "customerOrderNumber": "CU2701-0001 MacBook",
     "endUserCompanyName": "Menuiserie Duval", "orderTotal": 1049.9, "orderStatus": "OPEN", "vendorName": "APPLE"},
    {"ingramOrderNumber": "40-22222", "ingramOrderDate": "2026-11-18T09:30:00Z", "customerOrderNumber": "Stock",
     "endUserCompanyName": "Garage Martin", "orderTotal": "88.5", "orderStatus": "CLOSED"},
    {"ingram_order_number": "40-33333", "order_status": "CANCELLED", "end_user_company_name": ""},
]}
DETAIL = {"ingramOrderNumber": "40-11111", "orderStatus": "Shipped", "orderTotal": 1049.9, "currencyCode": "EUR",
          "lines": [{"ingramPartNumber": "8Q1234", "vendorPartNumber": "MX2E3FN/A", "partDescription": "MacBook Air",
                     "quantityOrdered": 1, "quantityConfirmed": 1, "unitPrice": 1049.9, "extendedPrice": 1049.9,
                     "lineStatus": "Shipped", "shipmentDetails": [{"shippedDate": "2026-11-21", "carrierDetails": [
                         {"carrierName": "DHL", "shippedDate": "2026-11-21", "trackingDetails": [
                             {"trackingNumber": "JD0001", "trackingUrl": "https://dhl.example/JD0001"},
                             {"trackingNumber": "JD0001"}]}]}]}]}


class FausseApi:
    """Remplace Connecteur.requete : route selon l'adresse et garde la trace des appels."""

    def __init__(self, refus_jeton=False, refus_une_fois=False):
        self.appels = []
        self.refus_jeton = refus_jeton
        self.refus_une_fois = refus_une_fois
        self.commandes = copy.deepcopy(COMMANDES)

    def __call__(self, connecteur, methode, url, **kw):
        self.appels.append((methode, url, kw))
        if url.endswith("/oauth/oauth20/token"):
            if self.refus_jeton:
                raise ErreurConnecteur("Ingram Micro refuse l'accès (401) : clé ou droits à vérifier.")
            return {"access_token": f"jeton-{len(self.appels)}", "token_type": "Bearer", "expires_in": 86399}
        if self.refus_une_fois:
            self.refus_une_fois = False
            raise ErreurConnecteur("Ingram Micro refuse l'accès (401) : clé ou droits à vérifier.")
        if url.endswith("/resellers/v6/catalog"):
            return CATALOGUE
        if url.endswith("/resellers/v6/catalog/priceandavailability"):
            return PRIX
        if url.endswith("/resellers/v6/orders/search"):
            return self.commandes
        if "/resellers/v6.1/orders/" in url:
            numero = url.rsplit("/", 1)[1]
            return DETAIL if numero == "40-11111" else {"ingramOrderNumber": numero, "lines": []}
        raise AssertionError(f"Adresse inattendue : {url}")

    def chemins(self):
        return [u.split(":443", 1)[1] for _, u, _ in self.appels]


def configurer(**reglages):
    Integration.objects.update_or_create(code="ingram", defaults={
        "active": True, "reglages": {"numero_client": "20-123456", **reglages}})
    return connecteur("ingram")


@mock.patch.dict(os.environ, ENV)
class ApiTests(TestCase):
    def setUp(self):
        cache.clear()
        self.api = FausseApi()
        p = mock.patch.object(Ingram, "requete", autospec=True, side_effect=self.api)
        p.start()
        self.addCleanup(p.stop)

    def test_secrets_dans_l_environnement_seulement(self):
        c = configurer()
        self.assertEqual(c.variable_secret(c.secrets[1]), "INTEGRATION_INGRAM_CLIENT_SECRET")
        self.assertEqual(c.fichier_coffre(c.secrets[1]), "psa-ingram-client-secret.txt")
        self.assertNotIn("secret-test", str(c.integration.reglages))
        with mock.patch.dict(os.environ, {"INTEGRATION_INGRAM_CLIENT_SECRET": ""}):
            self.assertIn("Secret de l'application (Client Secret)", c.manquants())

    def test_jeton_puis_entetes(self):
        c = configurer()
        c.api.rechercher("macbook")
        (m1, u1, k1), (m2, u2, k2) = self.api.appels
        self.assertEqual((m1, u1), ("POST", "https://api.ingrammicro.com:443/oauth/oauth20/token"))
        self.assertEqual(k1["donnees"], {"grant_type": "client_credentials", "client_id": "id-test",
                                         "client_secret": "secret-test"})
        self.assertEqual(u2, "https://api.ingrammicro.com:443/resellers/v6/catalog")
        self.assertEqual(k2["jeton"], "jeton-1")
        self.assertEqual(k2["params"], {"keyword": "macbook", "pageNumber": 1, "pageSize": 25})
        e = k2["entetes"]
        self.assertEqual((e["IM-CustomerNumber"], e["IM-CountryCode"], e["IM-SenderID"]), ("20-123456", "FR", "Zapram-PSA"))
        self.assertEqual(len(e["IM-CorrelationID"]), 32)
        # Le jeton est gardé en cache : pas de second appel au serveur d'authentification.
        c.api.rechercher("ipad")
        self.assertEqual(self.api.chemins().count("/oauth/oauth20/token"), 1)
        self.assertNotEqual(self.api.appels[1][2]["entetes"]["IM-CorrelationID"],
                            self.api.appels[2][2]["entetes"]["IM-CorrelationID"])

    def test_bac_a_sable(self):
        c = configurer(environnement="sandbox")
        c.api.rechercher("x")
        self.assertEqual(self.api.appels[0][1], "https://api.ingrammicro.com:443/oauth/oauth20/token")
        self.assertEqual(self.api.appels[1][1], "https://api.ingrammicro.com:443/sandbox/resellers/v6/catalog")

    def test_jeton_refuse_une_fois_est_renouvele(self):
        c = configurer()
        c.api.jeton()
        self.api.refus_une_fois = True
        produits, total = c.api.rechercher("x")
        self.assertEqual(total, 2)
        self.assertEqual(self.api.chemins().count("/oauth/oauth20/token"), 2)

    def test_numero_client_obligatoire(self):
        Integration.objects.update_or_create(code="ingram", defaults={"active": True, "reglages": {}})
        c = connecteur("ingram")
        self.assertIn("Numéro de compte revendeur", c.manquants())
        with self.assertRaisesMessage(ErreurConnecteur, "Numéro de compte revendeur"):
            c.api.rechercher("x")

    def test_prix_et_dispo_par_lots_de_50(self):
        c = configurer()
        c.api.prix_et_dispo([f"R{i}" for i in range(120)] + ["R1"])
        lots = [k["json_corps"]["products"] for m, u, k in self.api.appels if u.endswith("priceandavailability")]
        self.assertEqual([len(l) for l in lots], [50, 50, 20])
        params = [k["params"] for m, u, k in self.api.appels if u.endswith("priceandavailability")][0]
        self.assertEqual(params, {"includeAvailability": "true", "includePricing": "true"})

    def test_lecture_prix_et_suivi(self):
        p = prix_dispo(PRIX[0])
        self.assertEqual((p["prix_achat"], p["prix_public"], p["stock"], p["devise"]), (1049.9, 1299.0, 17, "EUR"))
        self.assertEqual([e["lieu"] for e in p["entrepots"]], ["Lyon", "Paris"])
        self.assertEqual(prix_dispo(PRIX[1])["erreur"], "Produit non autorisé")
        self.assertEqual(suivis(DETAIL), [{"numero": "JD0001", "url": "https://dhl.example/JD0001",
                                           "transporteur": "DHL", "expedie_le": "21/11/2026", "livre_le": ""}])
        # Même lecture si l'API répond en snake_case.
        self.assertEqual(suivis({"lines": [{"shipment_details": [{"carrier_details": [
            {"carrier_code": "UPS", "tracking_details": [{"tracking_number": "1Z"}]}]}]}]})[0]["transporteur"], "UPS")

    def test_tester_la_connexion(self):
        c = configurer()
        ok, message = tester(c)
        self.assertTrue(ok, message)
        self.assertIn("production, compte 20-123456", message)
        self.api.refus_jeton = True
        ok, message = tester(connecteur("ingram"))
        self.assertFalse(ok)
        self.assertIn("401", message)


@mock.patch.dict(os.environ, ENV)
class SynchroTests(TestCase):
    def setUp(self):
        cache.clear()
        self.api = FausseApi()
        p = mock.patch.object(Ingram, "requete", autospec=True, side_effect=self.api)
        p.start()
        self.addCleanup(p.stop)
        self.duval = Client.objects.create(nom="Menuiserie Duval", statut="client")
        self.duval.refresh_from_db()

    def test_commandes_et_rattachement(self):
        code = self.duval.code_client
        self.api.commandes["orders"][0]["customerOrderNumber"] = f"{code} MacBook"
        journal = lancer(configurer(), "commandes")
        self.assertEqual(journal.statut, "ok", journal.message)
        self.assertEqual(journal.crees, 3)
        c1 = CommandeIngram.objects.get(numero="40-11111")
        self.assertEqual(c1.client, self.duval)  # code client dans la référence
        self.assertEqual((c1.statut, c1.total, c1.devise), ("ouverte", Decimal("1049.90"), "EUR"))
        self.assertEqual(c1.suivis[0]["numero"], "JD0001")
        self.assertEqual(c1.lignes[0]["quantite"], 1)
        c2 = CommandeIngram.objects.get(numero="40-22222")
        self.assertIsNone(c2.client)
        self.assertEqual((c2.statut, c2.date.day, c2.total), ("fermee", 18, Decimal("88.50")))
        self.assertEqual(CommandeIngram.objects.get(numero="40-33333").statut, "annulee")
        lien = LienExterne.objects.get(integration="ingram", genre="client", id_externe="GARAGE MARTIN")
        self.assertIsNone(lien.client)
        # Second passage : rien de neuf ; seules les commandes en cours sont relues en détail.
        avant = len(self.api.chemins())
        journal = lancer(connecteur("ingram"), "commandes")
        self.assertEqual((journal.crees, journal.mis_a_jour), (0, 0))
        details = [c for c in self.api.chemins()[avant:] if "/v6.1/orders/" in c]
        self.assertEqual(details, ["/resellers/v6.1/orders/40-11111"])
        # Un client final rattaché une fois l'est ensuite automatiquement.
        martin = Client.objects.create(nom="Garage Martin", statut="client")
        lien.client = martin
        lien.save()
        lancer(connecteur("ingram"), "commandes")
        self.assertEqual(CommandeIngram.objects.get(numero="40-22222").client, martin)

    def test_synchro_refusee_si_desactive(self):
        c = configurer()
        Integration.objects.filter(code="ingram").update(active=False)
        journal = lancer(connecteur("ingram"), "commandes")
        self.assertEqual(journal.statut, "erreur")
        self.assertFalse(CommandeIngram.objects.exists())
        self.assertIsNotNone(c)


@mock.patch.dict(os.environ, ENV)
class EcransTests(TestCase):
    def setUp(self):
        cache.clear()
        self.api = FausseApi()
        p = mock.patch.object(Ingram, "requete", autospec=True, side_effect=self.api)
        p.start()
        self.addCleanup(p.stop)
        self.office = User.objects.create_user("ak-office", password="x", is_staff=True)
        GroupeAuthentik.objects.get_or_create(nom="Office")[0].membres.add(self.office)
        self.jp = User.objects.create_user("ak-jp", password="x", is_staff=True)
        self.duval = Client.objects.create(nom="Menuiserie Duval", statut="client")

    def test_catalogue_en_direct(self):
        configurer()
        self.client.force_login(self.office)
        r = self.client.get("/integrations/ingram/", {"q": "macbook"})
        self.assertEqual(r.status_code, 200)
        self.assertContains(r, "MacBook Air 13 M3")
        self.assertContains(r, "1\u202f049,90")  # séparateur des milliers de langues/formats/fr
        self.assertContains(r, "17 en stock")
        self.assertContains(r, "Non autorisé à l'achat")
        self.assertContains(r, "Produit non autorisé")

    def test_catalogue_erreur_lisible(self):
        configurer()
        self.api.refus_jeton = True
        self.client.force_login(self.office)
        r = self.client.get("/integrations/ingram/", {"q": "macbook"})
        self.assertContains(r, "refuse l&#x27;accès (401)")

    def test_droits(self):
        self.client.force_login(self.office)
        self.assertEqual(self.client.get("/integrations/ingram/").status_code, 404)  # désactivé
        configurer()
        self.assertEqual(self.client.get("/integrations/ingram/commandes/").status_code, 200)
        self.client.force_login(self.jp)  # sans le module Produits/Services
        self.assertEqual(self.client.get("/integrations/ingram/commandes/").status_code, 403)

    def test_rattacher_et_panneau_client(self):
        configurer()
        CommandeIngram.objects.create(numero="40-1", client_final="Duval SARL", statut="ouverte", total=Decimal("10"))
        CommandeIngram.objects.create(numero="40-2", client_final="duval sarl", statut="fermee")
        self.client.force_login(self.office)
        r = self.client.post("/integrations/ingram/commandes/40-1/rattacher/", {"client": self.duval.pk}, follow=True)
        self.assertContains(r, "et 1 autre(s) commande(s)")
        self.assertEqual(CommandeIngram.objects.filter(client=self.duval).count(), 2)
        self.assertEqual(LienExterne.objects.get(integration="ingram", id_externe="DUVAL SARL").client, self.duval)
        r = self.client.get(f"/clients/{self.duval.pk}/")
        self.assertContains(r, "Commandes Ingram Micro")
        self.assertContains(r, "40-1")
        self.client.force_login(self.jp)
        self.assertNotContains(self.client.get(f"/clients/{self.duval.pk}/"), "Commandes Ingram Micro")
