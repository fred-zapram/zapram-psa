import datetime
import re
from decimal import Decimal
from pathlib import Path

from django.conf import settings
from django.contrib.auth.models import User
from django.test import TestCase, override_settings
from django.utils import timezone, translation
from django.utils.formats import date_format

from langues import nombres
from langues.catalogue import LANGUES, PAR_CODE, langue
from langues.models import PreferenceLangue
from langues.po import catalogue_mo, entrees
from langues.services import langue_installation

LOCALE = Path(settings.BASE_DIR) / "locale"


class CatalogueTests(TestCase):
    def test_langues_proposees(self):
        self.assertEqual([x.code for x in LANGUES], ["fr", "en-gb", "en-us"])
        self.assertEqual([c for c, _ in settings.LANGUAGES], ["fr", "en-gb", "en-us"])

    def test_langue_de_la_famille(self):
        self.assertEqual(langue("en").code, "en-gb")
        self.assertEqual(langue("EN_us").code, "en-us")
        self.assertEqual(langue("de").code, "fr")

    @override_settings(PSA_LANGUE="en-us")
    def test_langue_installation(self):
        self.assertEqual(langue_installation(), "en-us")

    @override_settings(PSA_LANGUE="klingon")
    def test_langue_installation_inconnue(self):
        self.assertEqual(langue_installation(), "fr")


class TraductionsTests(TestCase):
    """Les catalogues livrés sont complets et compilés."""

    def test_anglais_complet(self):
        manquants = [e["msgid"] for e in entrees(LOCALE / "en/LC_MESSAGES/django.po")
                     if e["fuzzy"] or not all(e["msgstr"])]
        self.assertEqual(manquants, [], "Textes sans traduction anglaise : lancer makemessages puis traduire.")

    def test_variables_conservees(self):
        """Une traduction garde les mêmes %(variables)s que le texte d'origine. Au pluriel, chaque
        forme peut omettre le nombre (« son incident » / « ses %(n)s incidents »)."""
        motif = re.compile(r"%\(\w+\)[sd]")
        for code in ("en", "en_GB"):
            for e in entrees(LOCALE / f"{code}/LC_MESSAGES/django.po"):
                for t in filter(None, e["msgstr"]):
                    vars_t = set(motif.findall(t))
                    if e["msgid_plural"]:
                        permises = set(motif.findall(e["msgid"])) | set(motif.findall(e["msgid_plural"]))
                        communes = set(motif.findall(e["msgid"])) & set(motif.findall(e["msgid_plural"]))
                        self.assertTrue(communes <= vars_t <= permises, f"{code} : {e['msgid']!r}")
                    else:
                        self.assertEqual(vars_t, set(motif.findall(e["msgid"])), f"{code} : {e['msgid']!r}")

    def test_mo_a_jour(self):
        for code in ("en", "en_GB"):
            attendu = {}
            for e in entrees(LOCALE / f"{code}/LC_MESSAGES/django.po"):
                if e["fuzzy"] or not all(e["msgstr"]):
                    continue
                if e["msgid_plural"]:
                    attendu.update({(e["msgid"], i): t for i, t in enumerate(e["msgstr"])})
                else:
                    attendu[e["msgid"]] = e["msgstr"][0]
            compile_ = {k: v for k, v in catalogue_mo(LOCALE / f"{code}/LC_MESSAGES/django.mo").items() if k != ""}
            self.assertEqual(attendu, compile_, f"{code} : lancer python manage.py compilemessages")

    def test_britannique_et_americain(self):
        with translation.override("en-us"):
            self.assertEqual(translation.gettext("Catalogue"), "Catalog")
            self.assertEqual(translation.gettext("Tableau de bord"), "Dashboard")
        with translation.override("en-gb"):
            self.assertEqual(translation.gettext("Catalogue"), "Catalogue")
            self.assertEqual(translation.gettext("Tableau de bord"), "Dashboard")  # repris de « en »


class FormatsTests(TestCase):
    def test_dates(self):
        d = datetime.date(2026, 12, 4)
        attendus = {"fr": ("04/12/2026", "4 décembre 2026"), "en-gb": ("04/12/2026", "4 December 2026"),
                    "en-us": ("12/04/2026", "December 4, 2026")}
        for code, (court, long) in attendus.items():
            with translation.override(code):
                self.assertEqual(date_format(d, "SHORT_DATE_FORMAT"), court)
                self.assertEqual(date_format(d), long)

    def test_montants(self):
        attendus = {"fr": "12 345,60 €", "en-gb": "€12,345.60", "en-us": "€12,345.60"}
        for code, texte in attendus.items():
            with translation.override(code):
                self.assertEqual(nombres.montant(Decimal("12345.6"), 2), texte)
        with translation.override("en-gb"):
            self.assertEqual(nombres.montant(Decimal("-1234.5")), "-€1,234")
            self.assertEqual(nombres.montant(Decimal("-0.2")), "€0")
            self.assertEqual(nombres.montant(10, 0, "GBP"), "£10")

    def test_nombres(self):
        with translation.override("fr"):
            self.assertEqual(nombres.nombre("1234.50", grouper=False), "1234,5")
            self.assertEqual(nombres.nombre("3.00"), "3")
        with translation.override("en-us"):
            self.assertEqual(nombres.nombre("1234.50"), "1,234.5")

    def test_dates_relatives(self):
        aujourdhui = timezone.localdate()
        with translation.override("en-gb"):
            self.assertEqual(nombres.relatif(aujourdhui), "today")
            self.assertEqual(nombres.relatif(aujourdhui - datetime.timedelta(days=3)), "3 days ago")
            self.assertEqual(nombres.relatif(aujourdhui + datetime.timedelta(days=1)), "tomorrow")
        with translation.override("fr"):
            self.assertEqual(nombres.relatif(aujourdhui - datetime.timedelta(days=3)), "il y a 3 j")


class ChoixLangueTests(TestCase):
    def setUp(self):
        self.camille = User.objects.create_user("camille", password="x", is_staff=True)

    def test_francais_par_defaut(self):
        r = self.client.get("/connexion/")
        self.assertContains(r, '<html lang="fr">')
        self.assertContains(r, "Mot de passe")
        self.assertEqual(r["Content-Language"], "fr")

    def test_navigateur_anglais_ignore(self):
        r = self.client.get("/connexion/", HTTP_ACCEPT_LANGUAGE="en-GB,en;q=0.9")
        self.assertContains(r, "Mot de passe")

    @override_settings(PSA_LANGUE="en-us")
    def test_langue_de_l_installation(self):
        r = self.client.get("/connexion/")
        self.assertContains(r, '<html lang="en-us">')
        self.assertContains(r, "Password")

    def test_choix_sur_la_page_de_connexion(self):
        r = self.client.post("/preferences/langue/", {"langue": "en-gb", "suivant": "/connexion/"})
        self.assertRedirects(r, "/connexion/", fetch_redirect_response=False)
        self.assertEqual(r.cookies[settings.LANGUAGE_COOKIE_NAME].value, "en-gb")
        self.assertContains(self.client.get("/connexion/"), "Sign in")

    def test_choix_de_la_personne_connectee(self):
        self.client.force_login(self.camille)
        self.client.post("/preferences/langue/", {"langue": "en-us", "suivant": "/"})
        self.assertEqual(PreferenceLangue.objects.get(user=self.camille).langue, "en-us")
        r = self.client.get("/")
        self.assertContains(r, "Dashboard")
        self.assertContains(r, 'value="en-us" lang="en-us" selected')

    def test_choix_suivi_sur_un_autre_appareil(self):
        PreferenceLangue.objects.create(user=self.camille, langue="en-gb")
        self.client.force_login(self.camille)  # nouvelle session, sans cookie
        self.assertContains(self.client.get("/"), "Dashboard")

    def test_langue_inconnue_ignoree(self):
        self.client.force_login(self.camille)
        self.client.post("/preferences/langue/", {"langue": "xx", "suivant": "/"})
        self.assertFalse(PreferenceLangue.objects.exists())

    def test_redirection_externe_refusee(self):
        r = self.client.post("/preferences/langue/", {"langue": "en-gb", "suivant": "https://pirate.example/"})
        self.assertEqual(r["Location"], "/")

    def test_get_refuse(self):
        self.assertEqual(self.client.get("/preferences/langue/").status_code, 405)

    def test_codes_du_catalogue(self):
        self.assertEqual(set(PAR_CODE), {"fr", "en-gb", "en-us"})


class NomsDesModelesTests(TestCase):
    def test_liste_complete(self):
        """Chaque nom de champ traduit au démarrage figure dans libelles_modeles.py (pour makemessages)."""
        from langues.libelles import TRADUITS
        from langues.libelles_modeles import LIBELLES
        self.assertEqual(sorted(TRADUITS - set(LIBELLES)), [],
                         "Régénérer : python manage.py shell -c \"from langues.libelles import ecrire_liste; "
                         "ecrire_liste('langues/libelles_modeles.py')\"")

    def test_nom_de_champ_en_anglais(self):
        from support.models import Ticket
        with translation.override("en"):
            self.assertEqual(str(Ticket._meta.get_field("devis").verbose_name), "quote")


class EcheanceSlaTests(TestCase):
    """L'échéance SLA des tickets (« dans 2 j ») suit la langue, unités comprises."""

    def rendre(self, langue, delai):
        from types import SimpleNamespace

        from support.templatetags.support import echeance

        quand = timezone.now() + delai
        t = SimpleNamespace(prochaine_echeance=quand, premiere_reponse_due=quand, premiere_reponse_le=None)
        with translation.override(langue):
            return str(echeance(t, etat="ok"))

    def test_francais(self):
        html = self.rendre("fr", datetime.timedelta(days=3, minutes=5))
        self.assertIn("dans 3 j", html)
        self.assertIn("1re réponse attendue le", html)

    def test_anglais(self):
        html = self.rendre("en", datetime.timedelta(days=3, minutes=5))
        self.assertIn("in 3 days", html)
        self.assertIn("First response due", html)
        self.assertNotIn(" j<", html)
        self.assertIn("2 hrs overdue", self.rendre("en", -datetime.timedelta(hours=2, minutes=5)))


class TextesEnregistresAuDemarrageTests(TestCase):
    """Les textes posés au démarrage (cibles du chrono…) restent paresseux : ils suivent la langue de la
    page, pas celle du lancement (« Working on ce ticket? »)."""

    def test_designations_du_chrono(self):
        from chrono import cibles
        from projets.models import Tache
        from support.models import Probleme, Ticket

        attendu = {Ticket: "this ticket", Probleme: "this problem", Tache: "this task"}
        for modele, texte in attendu.items():
            with self.subTest(modele=modele.__name__), translation.override("en"):
                self.assertEqual(str(cibles.pour(modele).designation), texte)
