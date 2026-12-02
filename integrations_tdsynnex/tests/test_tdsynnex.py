"""Connecteur TD SYNNEX : tests avec des réponses simulées de l'API StreamOne Ion (aucun appel réseau)."""
import os
from decimal import Decimal
from unittest import mock

from django.contrib.auth.models import User
from django.core.cache import cache
from django.test import TestCase, override_settings

from clients.models import Client
from droits.models import GroupeAuthentik
from integrations.base import ErreurConnecteur
from integrations.execution import lancer, tester
from integrations.models import Integration, JournalSynchro, LienExterne
from integrations.registre import connecteur
from integrations_tdsynnex.connecteur import CLE_CACHE, TDSynnex
from integrations_tdsynnex.models import CommandeTDSynnex

BASE = "https://ion.tdsynnex.com"
COMPTE = "4242"
ENV = {"INTEGRATION_TDSYNNEX_JETON": "jeton-de-rafraichissement-factice"}

PRODUITS = {"data": [
    {"id": "MS-365-BP", "name": "Microsoft 365 Business Premium", "vendorName": "Microsoft",
     "category": "Productivité", "price": 18.6, "currency": "EUR", "billingPeriod": "Monthly"},
    {"id": "ACR-1", "name": "Acronis Cyber Protect", "vendorName": "Acronis", "price": "7.10",
     "currency": "EUR", "billingPeriod": "Annual"},
], "pagination": {"page": 1, "pageSize": 50, "totalRecords": 2, "totalPages": 1}}

CLIENTS = {"data": [
    {"id": "C-1", "name": "Menuiserie Duval", "email": "contact@duval.example"},
    {"id": "C-2", "name": "Cabinet Martin"},
], "pagination": {"page": 1, "pageSize": 50, "totalRecords": 2, "totalPages": 1}}


def commandes(statut="Processing"):
    return {"data": [
        {"id": "O-100", "customerId": "C-1", "status": statut, "total": 186.0, "currency": "EUR",
         "createdAt": "2026-11-28T09:15:00Z", "updatedAt": "2026-11-29T10:00:00Z",
         "items": [{"id": "L1", "productId": "MS-365-BP", "productName": "Microsoft 365 Business Premium",
                    "quantity": 10, "unitPrice": 18.6, "totalPrice": 186.0}]},
        {"id": "O-101", "customerId": "C-9", "status": "Draft", "total": 0, "currency": "EUR", "items": []},
    ], "pagination": {"page": 1, "pageSize": 50, "totalRecords": 2, "totalPages": 1}}


class FausseAPI:
    """Remplace Connecteur.requete : répond selon l'adresse, et garde la trace des appels."""

    def __init__(self, **reponses):
        self.reponses = {"/oauth/token": {"access_token": "acces-1", "token_type": "Bearer", "expires_in": 3600},
                         **reponses}
        self.appels = []

    def __call__(self, connecteur, methode, url, **kw):
        self.appels.append((methode, url, kw))
        for fin, reponse in self.reponses.items():
            if url.split("?")[0].endswith(fin):
                if isinstance(reponse, Exception):
                    raise reponse
                if isinstance(reponse, list):
                    suivante = reponse.pop(0)
                    if isinstance(suivante, Exception):
                        raise suivante
                    return suivante
                return reponse
        raise AssertionError(f"Appel inattendu : {methode} {url}")


def simuler(api):
    return mock.patch.object(TDSynnex, "requete", autospec=True, side_effect=api)


@mock.patch.dict(os.environ, ENV)
class ConnecteurTests(TestCase):
    def setUp(self):
        cache.delete(CLE_CACHE)
        Integration.objects.create(code="tdsynnex", active=True, reglages={"compte": COMPTE})
        self.td = connecteur("tdsynnex")

    def test_declaration(self):
        self.assertEqual(self.td.module, "produits")
        self.assertEqual(self.td.categorie, "Grossistes")
        self.assertEqual(TDSynnex.variable_secret(TDSynnex.secrets[0]), "INTEGRATION_TDSYNNEX_JETON")
        self.assertEqual(TDSynnex.fichier_coffre(TDSynnex.secrets[0]), "psa-tdsynnex-jeton.txt")
        self.assertEqual(self.td.manquants(), [])

    def test_secret_absent_bloque(self):
        with mock.patch.dict(os.environ, {"INTEGRATION_TDSYNNEX_JETON": ""}):
            self.assertIn("Jeton de rafraîchissement StreamOne Ion", self.td.manquants())

    def test_jeton_echange_puis_cache(self):
        api = FausseAPI(**{"/products": PRODUITS})
        with simuler(api):
            self.td.rechercher("365")
            self.td.rechercher("acronis")
        jetons = [a for a in api.appels if a[1].endswith("/oauth/token")]
        self.assertEqual(len(jetons), 1)  # le second appel réutilise le jeton d'accès en cache
        self.assertEqual(jetons[0][2]["donnees"],
                         {"grant_type": "refresh_token", "refresh_token": "jeton-de-rafraichissement-factice"})
        methode, url, kw = api.appels[1]
        self.assertEqual(url, f"{BASE}/api/v3/accounts/{COMPTE}/products")
        self.assertEqual(kw["jeton"], "acces-1")
        self.assertEqual(kw["params"]["search"], "365")

    def test_jeton_expire_renouvele_une_fois(self):
        cache.set(CLE_CACHE, "perime", 60)
        refus = ErreurConnecteur("TD SYNNEX refuse l'accès (401) : clé ou droits à vérifier.")
        api = FausseAPI(**{"/products": [refus, PRODUITS]})
        with simuler(api):
            produits, _ = self.td.rechercher()
        self.assertEqual(len(produits), 2)
        self.assertEqual([a[2].get("jeton") for a in api.appels if a[1].endswith("/products")], ["perime", "acces-1"])

    def test_prix_de_vente_conseille(self):
        Integration.objects.filter(code="tdsynnex").update(reglages={"compte": COMPTE, "coefficient": "1,5"})
        td = connecteur("tdsynnex")
        with simuler(FausseAPI(**{"/products": PRODUITS})):
            produits, pagination = td.rechercher()
        ms = produits[0]
        self.assertEqual((ms["achat"], ms["vente"], ms["facturation"]), (Decimal("18.60"), Decimal("27.90"), "Mensuel"))
        self.assertEqual(produits[1]["vente"], Decimal("10.65"))
        self.assertEqual(pagination["totalRecords"], 2)

    def test_recherche_filtree_localement_si_api_ignore_le_texte(self):
        with simuler(FausseAPI(**{"/products": PRODUITS})):
            produits, _ = self.td.rechercher("acronis")
        self.assertEqual([p["nom"] for p in produits], ["Acronis Cyber Protect"])

    def test_tester_connexion(self):
        with simuler(FausseAPI(**{"/products": PRODUITS})):
            ok, message = tester(self.td)
        self.assertTrue(ok, message)
        self.assertIn("4242", message)
        self.assertIn("2 produits", message)
        self.assertEqual(Integration.objects.get(code="tdsynnex").statut, "ok")

    def test_tester_connexion_refus(self):
        refus = ErreurConnecteur("TD SYNNEX refuse l'accès (401) : clé ou droits à vérifier.")
        with simuler(FausseAPI(**{"/oauth/token": refus})):
            ok, message = tester(self.td)
        self.assertFalse(ok)
        self.assertIn("401", message)

    def test_compte_absent(self):
        Integration.objects.filter(code="tdsynnex").update(reglages={})
        td = connecteur("tdsynnex")
        self.assertIn("Numéro de compte StreamOne Ion", td.manquants())
        with simuler(FausseAPI()), self.assertRaises(ErreurConnecteur):
            td.rechercher("x")

    def test_pagination_des_listes(self):
        page1 = {"data": [{"id": f"C-{i}", "name": f"Client {i}"} for i in range(50)],
                 "pagination": {"page": 1, "totalPages": 2}}
        page2 = {"data": [{"id": "C-50", "name": "Client 50"}], "pagination": {"page": 2, "totalPages": 2}}
        api = FausseAPI(**{"/customers": [page1, page2]})
        with simuler(api):
            self.assertEqual(len(list(self.td.pages("clients"))), 51)
        self.assertEqual([a[2]["params"]["page"] for a in api.appels if a[1].endswith("/customers")], [1, 2])


@mock.patch.dict(os.environ, ENV)
@override_settings(INTEGRATIONS_SYNCHRO_EN_FOND=False)
class SynchroTests(TestCase):
    def setUp(self):
        cache.delete(CLE_CACHE)
        Integration.objects.create(code="tdsynnex", active=True, reglages={"compte": COMPTE})
        self.td = connecteur("tdsynnex")
        self.duval = Client.objects.create(nom="Menuiserie Duval", statut="client")

    def test_clients_finaux_puis_commandes_rattachees(self):
        with simuler(FausseAPI(**{"/customers": CLIENTS})):
            journal = lancer(self.td, "clients")
        self.assertEqual((journal.statut, journal.crees), ("ok", 2))
        lien = LienExterne.objects.get(integration="tdsynnex", genre="client", id_externe="C-1")
        self.assertEqual(lien.libelle, "Menuiserie Duval")
        self.assertEqual(lien.donnees["email"], "contact@duval.example")
        lien.client = self.duval
        lien.save()

        with simuler(FausseAPI(**{"/orders": commandes()})):
            journal = lancer(self.td, "commandes")
        self.assertEqual((journal.statut, journal.crees), ("ok", 2))
        o = CommandeTDSynnex.objects.get(id_externe="O-100")
        self.assertEqual((o.client, o.statut, o.total, o.nb_articles), (self.duval, "en_traitement", Decimal("186.00"), 10))
        self.assertEqual(o.lignes[0]["libelle"], "Microsoft 365 Business Premium")
        self.assertIsNone(CommandeTDSynnex.objects.get(id_externe="O-101").client)

        # Deuxième passage : rien ne change, puis la commande est livrée.
        with simuler(FausseAPI(**{"/orders": commandes()})):
            journal = lancer(self.td, "commandes")
        self.assertEqual((journal.crees, journal.mis_a_jour, journal.ignores), (0, 0, 2))
        with simuler(FausseAPI(**{"/orders": commandes("Completed")})):
            journal = lancer(self.td, "commandes")
        self.assertEqual(journal.mis_a_jour, 1)
        self.assertEqual(CommandeTDSynnex.objects.get(id_externe="O-100").statut, "livree")

    def test_echec_reseau_journalise(self):
        with simuler(FausseAPI(**{"/orders": ErreurConnecteur("TD SYNNEX ne répond pas (timeout).")})):
            journal = lancer(self.td, "commandes")
        self.assertEqual(journal.statut, "erreur")
        self.assertIn("ne répond pas", journal.message)
        self.assertEqual(JournalSynchro.objects.filter(integration__code="tdsynnex", statut="erreur").count(), 1)


@mock.patch.dict(os.environ, ENV)
class EcransTests(TestCase):
    def setUp(self):
        cache.delete(CLE_CACHE)
        Integration.objects.create(code="tdsynnex", active=True, reglages={"compte": COMPTE})
        self.office = User.objects.create_user("ak-office", password="x", is_staff=True)
        GroupeAuthentik.objects.get_or_create(nom="Office")[0].membres.add(self.office)
        self.client.force_login(self.office)
        self.duval = Client.objects.create(nom="Menuiserie Duval", statut="client")

    def test_catalogue_en_direct(self):
        r = self.client.get("/integrations/tdsynnex/")
        self.assertContains(r, "Cherchez un produit")
        with simuler(FausseAPI(**{"/products": PRODUITS})):
            r = self.client.get("/integrations/tdsynnex/", {"q": "365"})
        self.assertContains(r, "Microsoft 365 Business Premium")
        self.assertContains(r, "18,60\u00a0€")
        self.assertContains(r, "23,25\u00a0€")  # 18,60 × 1,25

    def test_catalogue_erreur_lisible(self):
        refus = ErreurConnecteur("TD SYNNEX refuse l'accès (403) : clé ou droits à vérifier.")
        with simuler(FausseAPI(**{"/oauth/token": refus})):
            r = self.client.get("/integrations/tdsynnex/", {"q": "x"})
        self.assertContains(r, "refuse l&#x27;accès (403)")

    def test_rattacher_client_final(self):
        lien = LienExterne.objects.create(integration="tdsynnex", genre="client", id_externe="C-1", libelle="Duval SARL")
        CommandeTDSynnex.objects.create(id_externe="O-1", client_externe="C-1", statut="livree", total=Decimal("12"))
        r = self.client.get("/integrations/tdsynnex/clients/?filtre=a_rattacher")
        self.assertContains(r, "Duval SARL")
        r = self.client.post(f"/integrations/tdsynnex/clients/{lien.pk}/rattacher/", {"client": self.duval.pk})
        self.assertEqual(r.status_code, 302)
        self.assertEqual(CommandeTDSynnex.objects.get(id_externe="O-1").client, self.duval)
        r = self.client.get("/integrations/tdsynnex/commandes/")
        self.assertContains(r, "Menuiserie Duval")
        self.assertContains(r, "Livrée")

    def test_panneau_fiche_client(self):
        LienExterne.objects.create(integration="tdsynnex", genre="client", id_externe="C-1", libelle="Duval",
                                   client=self.duval)
        CommandeTDSynnex.objects.create(id_externe="O-7", client=self.duval, statut="en_traitement",
                                        lignes=[{"quantite": 3}])
        td = connecteur("tdsynnex")
        contexte = td.contexte_client(self.duval, None)
        self.assertEqual(contexte["nb_commandes"], 1)
        self.assertIsNone(td.contexte_client(Client.objects.create(nom="Autre"), None))
        r = self.client.get(f"/clients/{self.duval.pk}/")
        self.assertContains(r, "Commandes TD SYNNEX")
        self.assertContains(r, "Commande O-7")

    def test_reserve_au_module_produits(self):
        autre = User.objects.create_user("ak-jp", password="x", is_staff=True)
        self.client.force_login(autre)
        self.assertEqual(self.client.get("/integrations/tdsynnex/").status_code, 403)

    def test_desactive_404(self):
        Integration.objects.filter(code="tdsynnex").update(active=False)
        self.assertEqual(self.client.get("/integrations/tdsynnex/commandes/").status_code, 404)
