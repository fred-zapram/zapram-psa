"""Devise principale de l'installation : environnement, assistant, formatage selon la langue."""
from decimal import Decimal

from django.contrib.auth.models import User
from django.template import Context, Template
from django.test import TestCase, override_settings
from django.utils import translation

from clients.models import TrancheDeplacement
from installation.models import Installation
from langues import devises, nombres


class Base(TestCase):
    def setUp(self):
        devises.vider_cache()
        self.addCleanup(devises.vider_cache)

    def choisir(self, code):
        i = Installation.obtenir()
        i.devise = code
        i.save()


class DevisePrincipaleTests(Base):
    def test_euro_par_defaut(self):
        self.assertEqual(devises.devise_principale(), "EUR")

    @override_settings(PSA_DEVISE="usd")
    def test_environnement(self):
        self.assertEqual(devises.devise_principale(), "USD")

    @override_settings(PSA_DEVISE="XYZ")
    def test_environnement_inconnu_retombe_sur_l_euro(self):
        self.assertEqual(devises.devise_principale(), "EUR")

    @override_settings(PSA_DEVISE="GBP")
    def test_l_assistant_l_emporte_sur_l_environnement(self):
        Installation.obtenir()
        self.assertEqual(devises.devise_principale(), "GBP")  # devise vide : l'environnement
        self.choisir("USD")
        self.assertEqual(devises.devise_principale(), "USD")

    def test_relue_en_base_une_fois_par_requete(self):
        self.choisir("USD")
        with self.assertNumQueries(1):
            for _ in range(20):
                nombres.montant(10)
        self.assertEqual(nombres.montant(10), "10 $")


class FormatTests(Base):
    """Le symbole vient de la devise, sa place et les séparateurs de la langue."""

    def test_formats_par_langue_et_devise(self):
        attendus = {
            ("fr", "EUR"): "12 345,60 €", ("fr", "USD"): "12 345,60 $",
            ("fr", "GBP"): "12 345,60 £", ("fr", "CHF"): "12 345,60 CHF",
            ("en-us", "USD"): "$12,345.60", ("en-us", "EUR"): "€12,345.60",
            ("en-gb", "GBP"): "£12,345.60", ("en-gb", "CHF"): "CHF 12,345.60",
            ("en-us", "CAD"): "CA$12,345.60",
        }
        for (langue, code), texte in attendus.items():
            with self.subTest(langue=langue, devise=code), translation.override(langue):
                self.assertEqual(nombres.montant(Decimal("12345.6"), 2, code), texte)

    def test_devise_inconnue_affiche_son_code(self):
        with translation.override("en-us"):
            self.assertEqual(nombres.montant(5, 0, "SEK"), "SEK 5")

    def test_negatif(self):
        self.choisir("USD")
        with translation.override("en-us"):
            self.assertEqual(nombres.montant(Decimal("-1234.5"), 2), "-$1,234.50")

    def test_filtres_de_gabarit(self):
        self.choisir("USD")
        gabarit = Template("{% load espace %}{{ v|euros }}|{{ v|euros:2 }}|{{ v|en_devise:'EUR' }}|{{ rien|euros }}")
        with translation.override("en-us"):
            rendu = gabarit.render(Context({"v": Decimal("1500"), "rien": None}))
        self.assertEqual(rendu, "$1,500|$1,500.00|€1,500.00|—")

    def test_textes_des_documents(self):
        from envois.services import _euros as euros_mail
        from facturation.services import _euros as euros_facture
        from annexes.latex import _euros as euros_latex

        self.choisir("USD")
        with translation.override("fr"):
            self.assertEqual(euros_mail(Decimal("1234.5")), "1 234,50 $")
            self.assertEqual(euros_facture(Decimal("1234.5")), "1 234,50 $")
        self.assertEqual(euros_latex(Decimal("1234.5")), "1~234,50~\\$")
        self.assertIn("15,00 $", str(TrancheDeplacement(jusqu_a_km=20, prix=Decimal("15"))))


class AssistantTests(Base):
    def setUp(self):
        super().setUp()
        admin = User.objects.create_user("admin", password="x", is_staff=True, is_superuser=True)
        self.client.force_login(admin)

    def test_choisie_a_l_etape_societe_puis_modifiable(self):
        page = self.client.get("/reglages/installation/societe/")
        self.assertContains(page, "Devise principale")
        self.assertContains(page, '<option value="EUR" selected>')
        r = self.client.post("/reglages/installation/societe/", {"societe_nom": "Exemple Conseil", "devise": "USD"})
        self.assertRedirects(r, "/reglages/installation/charte/")
        self.assertEqual(Installation.courante().devise, "USD")
        self.assertEqual(devises.devise_principale(), "USD")
        # Réglages › Installation : on revient sur l'étape pour en changer.
        page = self.client.get("/reglages/installation/societe/?retour=recap")
        self.assertContains(page, '<option value="USD" selected>')
        r = self.client.post("/reglages/installation/societe/",
                             {"societe_nom": "Exemple Conseil", "devise": "GBP", "retour": "recap"})
        self.assertRedirects(r, "/reglages/installation/")
        self.assertEqual(devises.devise_principale(), "GBP")

    @override_settings(PSA_DEVISE="CHF")
    def test_propose_la_devise_de_l_environnement(self):
        page = self.client.get("/reglages/installation/societe/")
        self.assertContains(page, '<option value="CHF" selected>')

    def test_devise_inconnue_refusee(self):
        r = self.client.post("/reglages/installation/societe/", {"societe_nom": "Exemple Conseil", "devise": "XYZ"})
        self.assertEqual(r.status_code, 200)
        self.assertEqual(Installation.courante().devise, "")

    def test_tableau_de_bord_en_dollars(self):
        self.choisir("USD")
        page = self.client.get("/")
        self.assertEqual(page.status_code, 200)
        self.assertNotIn(" €", page.content.decode())
