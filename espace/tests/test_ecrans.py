from django.contrib.auth.models import User
from django.core.exceptions import ValidationError
from django.test import TestCase

from clients.models import Client, Contact, Contrat, Site, creer_grille_exemple
from espace.templatetags.espace import euros, initiales, pluriel


class AccesTests(TestCase):
    def test_anonyme_renvoye_a_la_connexion(self):
        for url in ["/", "/clients/", "/pipeline/", "/relances/"]:
            self.assertRedirects(self.client.get(url), f"/connexion/?next={url}")

    def test_compte_hors_equipe_refuse(self):
        self.client.force_login(User.objects.create_user("portail", password="x"))
        self.assertEqual(self.client.get("/clients/").status_code, 302)

    def test_connexion_et_deconnexion(self):
        User.objects.create_user("secours", password="mot-de-passe-solide-123", is_staff=True)
        self.assertContains(self.client.get("/connexion/"), "Connexion")
        r = self.client.post("/connexion/", {"username": "secours", "password": "mot-de-passe-solide-123"})
        self.assertRedirects(r, "/")
        self.assertEqual(self.client.get("/deconnexion/").status_code, 405)
        self.assertRedirects(self.client.post("/deconnexion/"), "/connexion/")

    def test_ancienne_adresse_de_connexion(self):
        self.assertRedirects(self.client.get("/admin/login/?next=/admin/"), "/connexion/?next=/admin/")


class EcransSocleTests(TestCase):
    def setUp(self):
        # Contrats (Commerce) et Déplacements (Produits et services) ne sont plus dans Relation client.
        self.camille = User.objects.create_user("camille", password="x", is_staff=True, is_superuser=True)
        self.client.force_login(self.camille)
        self.c = Client.objects.create(nom="Menuiserie Duval", statut="client")
        creer_grille_exemple()

    def test_pages(self):
        site = Site.objects.create(client=self.c, commune="Valence", distance_ar_km=34, montagne=True)
        contact = Contact.objects.create(nom="Duval", prenom="Sophie")
        contact.clients.add(self.c)
        contrat = Contrat.objects.create(client=self.c, type="maintenance", debut="2026-01-01")
        for url in ["/", "/clients/", "/clients/?q=duval&statut=client&type=pro", "/clients/nouveau/",
                    f"/clients/{self.c.pk}/", f"/clients/{self.c.pk}/modifier/",
                    f"/clients/{self.c.pk}/sites/nouveau/", f"/sites/{site.pk}/", "/contacts/",
                    "/contacts/?q=sophie", "/contacts/nouveau/", f"/contacts/{contact.pk}/",
                    "/contrats/", "/contrats/?vue=tous", "/contrats/nouveau/", f"/contrats/{contrat.pk}/",
                    "/deplacements/", "/recherche/?q=duv"]:
            with self.subTest(url=url):
                self.assertEqual(self.client.get(url).status_code, 200)
        self.assertContains(self.client.get(f"/clients/{self.c.pk}/"), "39,00")

    def test_creer_une_societe(self):
        r = self.client.post("/clients/nouveau/", {"categorie": "particulier", "statut": "prospect",
                                                  "nom": "DURAND Marie"})
        c = Client.objects.get(nom="DURAND Marie")
        self.assertRedirects(r, f"/clients/{c.pk}/")
        self.assertEqual(c.code, "DURAND-MARIE")

    def test_siren_refuse_pour_un_particulier(self):
        r = self.client.post("/clients/nouveau/", {"categorie": "particulier", "statut": "prospect", "nom": "X",
                                                  "siren": "123456789"})
        self.assertContains(r, "Un particulier n&#x27;a pas de SIREN.")

    def test_note_attribuee_a_son_auteur(self):
        self.client.post(f"/clients/{self.c.pk}/note/", {"type": "appel", "date": "2026-11-30",
                                                        "texte": "Premier appel"})
        self.assertEqual(self.c.historique.get().auteur, self.camille)
        self.assertContains(self.client.get(f"/clients/{self.c.pk}/"), "Premier appel")

    def test_calcul_de_deplacement(self):
        r = self.client.get("/deplacements/", {"distance": "34", "montagne": "on", "peage": "2.5"})
        self.assertEqual(str(r.context["resultat"]["prix"]), "41.50")
        r = self.client.get("/deplacements/", {"distance": "60"})
        self.assertIsNone(r.context["resultat"]["prix"])

    def test_retour_externe_ignore(self):
        contact = Contact.objects.create(nom="Duval")
        r = self.client.post(f"/contacts/{contact.pk}/", {"nom": "Duval", "suivant": "//pirate.example"})
        self.assertRedirects(r, "/contacts/")


class OutilsTests(TestCase):
    def test_formats(self):
        self.assertEqual(euros(12345.6), "12 346 €")
        self.assertEqual(euros("39", 2), "39,00 €")
        self.assertEqual(euros(None), "—")
        self.assertEqual(initiales("Menuiserie Duval"), "MD")
        self.assertEqual((pluriel(0), pluriel(1), pluriel(2)), ("", "", "s"))


class FicheClientTests(TestCase):
    def setUp(self):
        self.camille = User.objects.create_user("camille", password="x", is_staff=True)
        self.client.force_login(self.camille)
        self.c = Client.objects.create(nom="Mairie de Valence", statut="client")

    def test_type_de_client_fixe_particulier_ou_pro(self):
        self.c.categorie = Client.Categorie.PARTICULIER
        self.c.save()
        self.assertTrue(self.c.est_particulier)
        self.c.categorie = Client.Categorie.COLLECTIVITE
        self.c.save()
        self.assertEqual(self.c.type, Client.Type.PROFESSIONNEL)

    def test_duns_a_neuf_chiffres(self):
        c = Client(nom="Duval", categorie="pme", duns="12-345-6789")
        c.full_clean()
        self.assertEqual(c.duns, "123456789")
        with self.assertRaises(ValidationError):
            Client(nom="Duval", categorie="pme", duns="1234").full_clean()

    def test_modifier_la_fiche(self):
        r = self.client.post(f"/clients/{self.c.pk}/modifier/", {
            "categorie": "collectivite", "statut": "client", "nom": "Mairie de Valence", "code": "MV",
            "duns": "123 456 789", "compte_apple": "1234567", "note_privee": "Code portail : voir 1Password"})
        self.assertRedirects(r, f"/clients/{self.c.pk}/")
        self.c.refresh_from_db()
        self.assertEqual((self.c.categorie, self.c.duns, self.c.compte_apple), ("collectivite", "123456789", "1234567"))
        r = self.client.get(f"/clients/{self.c.pk}/")
        for texte in ("Collectivité", "123456789", "Compte Apple (SAP)", "Note privée", "Code portail"):
            self.assertContains(r, texte)

    def test_type_obligatoire_dans_le_formulaire(self):
        r = self.client.post(f"/clients/{self.c.pk}/modifier/", {"statut": "client", "nom": "Mairie"})
        self.assertEqual(r.status_code, 200)
        self.assertIn("categorie", r.context["form"].errors)

    def test_bloc_note_privee(self):
        r = self.client.post(f"/clients/{self.c.pk}/note-privee/", {"note_privee": "Ne pas relancer avant mars"})
        self.assertRedirects(r, f"/clients/{self.c.pk}/")
        self.c.refresh_from_db()
        self.assertEqual(self.c.note_privee, "Ne pas relancer avant mars")
        self.assertEqual(self.client.get(f"/clients/{self.c.pk}/note-privee/").status_code, 405)

    def test_filtre_par_type_de_client(self):
        Client.objects.create(nom="Club de foot", categorie="association")
        r = self.client.get("/clients/?type=association")
        self.assertContains(r, "Club de foot")
        self.assertNotContains(r, "Mairie de Valence")

    def test_barre_laterale(self):
        r = self.client.get("/clients/")
        self.assertContains(r, "Relation client")
        self.assertContains(r, 'data-libelle="Clients"')
        self.assertContains(r, "data-barre-bascule")
        self.assertNotContains(r, "Sociétés")
