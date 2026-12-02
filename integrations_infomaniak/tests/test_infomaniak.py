"""Connecteur Infomaniak : API simulée (aucun appel réseau)."""
import os
from datetime import date, timedelta
from unittest import mock

from django.contrib.auth.models import User
from django.test import TestCase

from clients.models import Client
from integrations.base import Connecteur, ErreurConnecteur
from integrations.execution import lancer, tester
from integrations.models import Integration, LienExterne
from integrations.registre import connecteur
from integrations_infomaniak.models import ProduitInfomaniak

BIENTOT = date.today() + timedelta(days=10)


def faux_infomaniak(appels, comptes=True, produits=None):
    produits = produits if produits is not None else [
        {"id": 101, "account_id": 5001, "service_name": "domain", "customer_name": "exemple.fr",
         "expired_at": 1893456000},
        {"id": 102, "account_id": 5002, "service_name": "email_hosting", "customer_name": "duval.fr",
         "internal_name": "Messagerie Duval", "expired_at": BIENTOT.isoformat()},
        {"id": 103, "account_id": 5002, "service_name": "ksuite", "customer_name": "kSuite Duval", "expired_at": 0},
        {"account_id": 5002},
    ]

    def requete(self, methode, url, **kw):
        appels.append((methode, url, kw))
        chemin = url.replace("https://api.infomaniak.com", "")
        if chemin == "/1/accounts":
            if not comptes:
                raise ErreurConnecteur("Infomaniak refuse l'accès (403) : clé ou droits à vérifier.")
            return {"result": "success", "data": [{"id": 5001, "name": "Exemple"},
                                                  {"id": 5002, "name": "Menuiserie Duval CU2612-0009"}]}
        if chemin == "/1/products":
            return {"result": "success", "data": produits, "page": 1, "pages": 1, "total": len(produits)}
        raise AssertionError(url)
    return requete


@mock.patch.dict(os.environ, {"INTEGRATION_INFOMANIAK_JETON": "jeton-de-test"})
class InfomaniakTests(TestCase):
    def setUp(self):
        Integration.objects.create(code="infomaniak", active=True)
        self.admin = User.objects.create_user("admin", password="x", is_staff=True, is_superuser=True)
        self.client.force_login(self.admin)
        self.c = Client.objects.create(nom="Menuiserie Duval", statut="client")
        Client.objects.filter(pk=self.c.pk).update(code_client="CU2612-0009")
        self.appels = []
        faux = mock.patch.object(Connecteur, "requete", faux_infomaniak(self.appels))
        faux.start()
        self.addCleanup(faux.stop)

    def synchro(self):
        return lancer(connecteur("infomaniak"), "produits")

    def test_connexion(self):
        ok, message = tester(connecteur("infomaniak"))
        self.assertTrue(ok, message)
        self.assertIn("4 produit(s)", message)
        self.assertEqual(self.appels[0][2]["jeton"], "jeton-de-test")

    def test_erreur_de_l_api(self):
        with mock.patch.object(Connecteur, "requete", return_value={"result": "error", "error": {"description": "Jeton révoqué"}}):
            ok, message = tester(connecteur("infomaniak"))
        self.assertFalse(ok)
        self.assertIn("Jeton révoqué", message)

    def test_synchro_produits_et_comptes(self):
        self.synchro()
        self.assertEqual(ProduitInfomaniak.objects.count(), 3)
        domaine = ProduitInfomaniak.objects.get(id_externe="101")
        self.assertEqual((domaine.nom, domaine.service_affiche, domaine.expire_le), ("exemple.fr", "Domaine", date(2030, 1, 1)))
        self.assertIsNone(domaine.client)
        self.assertIsNone(domaine.etat)
        mail = ProduitInfomaniak.objects.get(id_externe="102")
        # Le compte porte le code client dans son nom : rattaché tout seul, ses produits aussi.
        self.assertEqual(mail.client, self.c)
        self.assertEqual(mail.etat, ("attention", "Expire bientôt"))
        self.assertIsNone(ProduitInfomaniak.objects.get(id_externe="103").expire_le)
        liens = dict(LienExterne.objects.filter(integration="infomaniak", genre="compte").values_list("id_externe", "libelle"))
        self.assertEqual(liens, {"5001": "Exemple", "5002": "Menuiserie Duval CU2612-0009"})

    def test_sans_droit_sur_les_comptes(self):
        with mock.patch.object(Connecteur, "requete", faux_infomaniak(self.appels, comptes=False)):
            self.synchro()
        self.assertEqual(LienExterne.objects.get(id_externe="5001").libelle, "Compte 5001")
        self.assertEqual(ProduitInfomaniak.objects.count(), 3)

    def test_produit_disparu_retire(self):
        self.synchro()
        with mock.patch.object(Connecteur, "requete", faux_infomaniak(self.appels, produits=[
                {"id": 101, "account_id": 5001, "service_name": "domain", "customer_name": "exemple.fr"}])):
            self.synchro()
        self.assertEqual(list(ProduitInfomaniak.objects.values_list("id_externe", flat=True)), ["101"])

    def test_rattacher_a_la_main(self):
        self.synchro()
        exemple = Client.objects.create(nom="EXEMPLE", statut="client")
        lien = LienExterne.objects.get(id_externe="5001")
        r = self.client.post(f"/integrations/infomaniak/comptes/{lien.pk}/rattacher/", {"client": exemple.pk})
        self.assertRedirects(r, "/integrations/infomaniak/comptes/", fetch_redirect_response=False)
        self.assertEqual(ProduitInfomaniak.objects.get(id_externe="101").client, exemple)
        self.synchro()  # un rattachement manuel survit aux synchros
        self.assertEqual(ProduitInfomaniak.objects.get(id_externe="101").client, exemple)

    def test_ecrans_et_panneau(self):
        self.synchro()
        r = self.client.get("/integrations/infomaniak/")
        self.assertContains(r, "exemple.fr")
        self.assertContains(r, "Expire bientôt")
        self.assertContains(self.client.get("/integrations/infomaniak/?vue=a_rattacher"), "exemple.fr")
        self.assertNotContains(self.client.get("/integrations/infomaniak/?vue=a_rattacher"), "duval.fr")
        self.assertContains(self.client.get("/integrations/infomaniak/comptes/"), "2 produits")
        fiche = self.client.get(f"/clients/{self.c.pk}/")
        self.assertContains(fiche, "Infomaniak")
        self.assertContains(fiche, "duval.fr")
        autre = Client.objects.create(nom="Autre", statut="client")
        self.assertNotContains(self.client.get(f"/clients/{autre.pk}/"), "Infomaniak")

    def test_desactive_ecrans_fermes(self):
        from droits.models import GroupeAuthentik
        technicien = User.objects.create_user("tech", password="x", is_staff=True)
        GroupeAuthentik.objects.get_or_create(nom="IT")[0].membres.add(technicien)
        self.client.force_login(technicien)
        self.assertEqual(self.client.get("/integrations/infomaniak/").status_code, 200)
        Integration.objects.update(active=False)
        self.assertEqual(self.client.get("/integrations/infomaniak/").status_code, 404)
