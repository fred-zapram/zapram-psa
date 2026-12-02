from django.contrib.auth.models import User
from django.core.exceptions import ValidationError
from django.test import TestCase
from django.utils import timezone

from espace.forms import ClientForm

from clients.models import Client, Contrat


class ClientTests(TestCase):
    def test_code_et_dossier_automatiques(self):
        c = Client.objects.create(nom="Cabinet Martin Avocats")
        self.assertEqual(c.code, "CABINET-MARTIN-A")
        code = f"CU{timezone.localdate():%y%m}-0001"
        self.assertEqual(c.code_client, code)
        # Le dossier porte le code, pas le nom : anonyme dans Nextcloud.
        self.assertEqual(c.dossier_nextcloud, f"EXEMPLE/CLIENTS/{code}/")

    def test_code_client_incremental_tous_types(self):
        pro = Client.objects.create(nom="Garage Rhône")
        part = Client.objects.create(nom="Durand Marie", type=Client.Type.PARTICULIER)
        asso = Client.objects.create(nom="Association des Amis de Valence")
        self.assertEqual([c.code_client[-4:] for c in (pro, part, asso)], ["0001", "0002", "0003"])

    def test_code_client_sans_remise_a_zero(self):
        # Un client créé un mois précédent garde son code ; le compteur continue.
        Client.objects.create(nom="Ancien")
        Client.objects.filter(nom="Ancien").update(code_client="CU2601-0041")
        c = Client.objects.create(nom="Nouveau")
        self.assertEqual(c.code_client, f"CU{timezone.localdate():%y%m}-0042")

    def test_code_client_immuable(self):
        c = Client.objects.create(nom="Boulangerie")
        code = c.code_client
        c.nom = "Boulangerie des Halles"
        c.save()
        c.refresh_from_db()
        self.assertEqual(c.code_client, code)
        self.assertNotIn("code_client", ClientForm().fields)

    def test_code_unique(self):
        a = Client.objects.create(nom="Garage Rhône")
        b = Client.objects.create(nom="Garage Rhône")
        self.assertNotEqual(a.code, b.code)

    def test_siren(self):
        with self.assertRaises(ValidationError):
            Client(nom="X", siren="12345").full_clean()
        with self.assertRaises(ValidationError):
            Client(nom="Durand Marie", type=Client.Type.PARTICULIER, siren="123456789").full_clean()
        Client(nom="X", siren="123456789").full_clean()

    def test_contrat_dates(self):
        c = Client.objects.create(nom="X")
        with self.assertRaises(ValidationError):
            Contrat(client=c, type="maintenance", debut="2027-01-01", fin="2026-01-01").full_clean()


class EcransTests(TestCase):
    def setUp(self):
        self.admin = User.objects.create_superuser("camille", "", "mot-de-passe-solide-123")
        self.client.force_login(self.admin)

    def test_pages_principales(self):
        c = Client.objects.create(nom="Boulangerie des Halles")
        for url in ["/admin/", "/admin/clients/client/", "/admin/clients/client/add/",
                    f"/admin/clients/client/{c.pk}/change/", "/admin/clients/contact/",
                    "/admin/clients/contrat/", "/admin/clients/tranchedeplacement/"]:
            with self.subTest(url=url):
                self.assertEqual(self.client.get(url).status_code, 200)

    def test_creation_avec_note_attribue_auteur_et_responsable(self):
        r = self.client.post("/admin/clients/client/add/", {
            "categorie": "particulier", "statut": "prospect", "nom": "Durand Marie", "code": "",
            "sites-TOTAL_FORMS": "0", "sites-INITIAL_FORMS": "0",
            "Contact_clients-TOTAL_FORMS": "0", "Contact_clients-INITIAL_FORMS": "0",
            "contrats-TOTAL_FORMS": "0", "contrats-INITIAL_FORMS": "0",
            "domaines_mail-TOTAL_FORMS": "0", "domaines_mail-INITIAL_FORMS": "0",
            "historique-TOTAL_FORMS": "1", "historique-INITIAL_FORMS": "0",
            "historique-0-date": "30/11/2026", "historique-0-type": "appel", "historique-0-texte": "Premier appel",
        })
        self.assertEqual(r.status_code, 302, r.content[:3000])
        c = Client.objects.get(nom="Durand Marie")
        self.assertEqual(c.responsable, self.admin)
        self.assertEqual(c.historique.get().auteur, self.admin)
