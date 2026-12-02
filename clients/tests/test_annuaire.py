import io
import json
import urllib.error
from unittest import mock

from django.contrib.auth.models import User
from django.test import TestCase

from clients import annuaire
from clients.models import Client

REPONSE = {"results": [{
    "siren": "888207859", "nom_complet": "EXEMPLE (EXEMPLE)", "nom_raison_sociale": "EXEMPLE",
    "activite_principale": "62.01Z", "section_activite_principale": "J",
    "tranche_effectif_salarie": "12", "etat_administratif": "A", "date_creation": "2020-08-24",
    "siege": {"numero_voie": "12", "type_voie": "RUE", "libelle_voie": "DE LA PAIX",
              "code_postal": "26000", "libelle_commune": "VALENCE",
              "adresse": "12 RUE DE LA PAIX 26000 VALENCE"},
    "dirigeants": [{"nom": "Martin", "prenoms": "Claire Marie", "qualite": "Présidente de SAS"}],
}], "total_results": 1}


def faux_appel(donnees=REPONSE):
    return mock.patch("clients.annuaire.urllib.request.urlopen",
                      return_value=io.BytesIO(json.dumps(donnees).encode()))


class AnnuaireTests(TestCase):
    def test_normalisation(self):
        with faux_appel() as appel:
            r = annuaire.rechercher("exemple")[0]
        self.assertIn("q=exemple", appel.call_args[0][0].full_url)
        self.assertEqual(r["nom"], "EXEMPLE")
        self.assertEqual(r["secteur"], "Information et communication (62.01Z)")
        self.assertEqual(r["effectif"], 20)
        self.assertEqual((r["adresse"], r["code_postal"], r["commune"]),
                         ("12 Rue De La Paix", "26000", "Valence"))
        self.assertEqual(r["dirigeant"], "Claire MARTIN")
        self.assertTrue(r["active"])

    def test_adresse_de_repli(self):
        siege = {"adresse": "ZA DES PLATIERES 38070 SAINT-QUENTIN-FALLAVIER", "code_postal": "38070"}
        self.assertEqual(annuaire.normaliser({"siege": siege})["adresse"], "Za Des Platieres")

    def test_trop_court_sans_appel(self):
        with faux_appel() as appel:
            self.assertEqual(annuaire.rechercher("ab"), [])
        appel.assert_not_called()

    def test_panne(self):
        with mock.patch("clients.annuaire.urllib.request.urlopen",
                        side_effect=urllib.error.URLError("hors ligne")):
            with self.assertRaises(annuaire.AnnuaireIndisponible):
                annuaire.rechercher("exemple")


class EcransAnnuaireTests(TestCase):
    def setUp(self):
        self.client.force_login(User.objects.create_user("camille", password="x", is_staff=True))

    def test_recherche_signale_les_fiches_existantes(self):
        Client.objects.create(nom="Exemple", siren="888207859")
        with faux_appel():
            r = self.client.get("/clients/annuaire/?q=exemple").json()
        self.assertTrue(r["resultats"][0]["deja"])

    def test_recherche_en_panne(self):
        with mock.patch("clients.annuaire.urllib.request.urlopen", side_effect=TimeoutError()):
            r = self.client.get("/clients/annuaire/?q=exemple")
        self.assertEqual(r.status_code, 502)
        self.assertIn("erreur", r.json())

    def test_recherche_reservee_a_l_equipe(self):
        self.client.logout()
        self.assertEqual(self.client.get("/clients/annuaire/?q=exemple").status_code, 302)

    def test_creation_avec_adresse_cree_le_siege(self):
        self.client.post("/clients/nouveau/", {
            "categorie": "pme", "statut": "prospect", "nom": "EXEMPLE", "siren": "888207859",
            "adresse": "12 Rue De La Paix", "code_postal": "26000", "commune": "Valence"})
        site = Client.objects.get(siren="888207859").sites.get()
        self.assertEqual((site.nom, site.commune), ("Siège", "Valence"))

    def test_mettre_a_jour(self):
        c = Client.objects.create(nom="Exemple SAS", siren="888207859", secteur="Informatique")
        with faux_appel():
            r = self.client.post(f"/clients/{c.pk}/actualiser/", follow=True)
        c.refresh_from_db()
        self.assertEqual((c.secteur, c.effectif), ("Information et communication (62.01Z)", 20))
        self.assertEqual(c.nom, "Exemple SAS")  # jamais écrasé
        self.assertEqual(c.sites.get().commune, "Valence")
        self.assertContains(r, "raison sociale officielle")

    def test_mettre_a_jour_entreprise_cessee_ou_inconnue(self):
        c = Client.objects.create(nom="Exemple", siren="888207859")
        cessee = {"results": [dict(REPONSE["results"][0], etat_administratif="C")]}
        with faux_appel(cessee):
            self.assertContains(self.client.post(f"/clients/{c.pk}/actualiser/", follow=True), "cessée")
        with faux_appel({"results": []}):
            self.assertContains(self.client.post(f"/clients/{c.pk}/actualiser/", follow=True), "introuvable")

    def test_mettre_a_jour_sans_siren(self):
        c = Client.objects.create(nom="DURAND Marie", type="part")
        with faux_appel() as appel:
            r = self.client.post(f"/clients/{c.pk}/actualiser/", follow=True)
        appel.assert_not_called()
        self.assertContains(r, "SIREN")


class CategorieTests(TestCase):
    def test_type_de_client_devine(self):
        from clients.annuaire import normaliser
        cas = [({"nature_juridique": "9220"}, "association"), ({"nature_juridique": "7210"}, "collectivite"),
               ({"nature_juridique": "5710", "tranche_effectif_salarie": "02"}, "tpe"),
               ({"nature_juridique": "5710", "tranche_effectif_salarie": "21"}, "pme"),
               ({"nature_juridique": "5710"}, "")]
        for donnees, attendu in cas:
            with self.subTest(donnees=donnees):
                self.assertEqual(normaliser(donnees)["categorie"], attendu)
