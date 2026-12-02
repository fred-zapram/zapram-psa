"""Thème de l'installation : neutre par défaut, thème maison, repli sur le neutre."""
from django.conf import settings
from django.test import TestCase, override_settings

from config import theme


class ThemeTests(TestCase):
    def setUp(self):
        theme._lire.cache_clear()

    def tearDown(self):
        theme._lire.cache_clear()

    @override_settings(PSA_THEME="neutre", PSA_SOCIETE_NOM="Exemple SARL")
    def test_neutre_sans_logo_affiche_le_nom_de_la_societe(self):
        t = theme.theme_actif()
        self.assertNotIn("logo_blanc", t["fichiers"])
        self.assertIn("icone", t["fichiers"])
        page = self.client.get("/connexion/").content.decode()
        self.assertIn("Exemple SARL", page)
        self.assertIn("--klein: #1F5F6B", page)
        self.assertNotIn("Zapram ·", page)
        self.assertNotIn("themes/zapram", page)

    def test_lien_vers_le_code_source(self):
        """AGPL, article 13 : chaque utilisateur peut obtenir le code, y compris d'une version modifiée."""
        self.assertContains(self.client.get("/connexion/"), 'href="https://github.com/fred-zapram/zapram-psa"')
        with override_settings(PSA_SOURCE_URL="https://git.exemple.fr/psa-maison",
                               ALLOWED_HOSTS=["support.exemple.fr", "testserver"]):
            self.assertContains(self.client.get("/connexion/"), 'href="https://git.exemple.fr/psa-maison"')
            portail = self.client.get("/connexion/", HTTP_HOST="support.exemple.fr")
            self.assertContains(portail, 'href="https://git.exemple.fr/psa-maison"')
            self.assertContains(portail, "portail-pied")

    def test_theme_maison_dans_un_dossier_externe(self):
        """Un thème rangé hors du code (PSA_THEMES_DOSSIER) : couleurs, logo, identité LaTeX."""
        import json
        import tempfile
        from pathlib import Path

        from django.contrib.staticfiles import finders

        with tempfile.TemporaryDirectory() as dossier:
            t = Path(dossier) / "maison"
            (t / "latex").mkdir(parents=True)
            (t / "theme.json").write_text(json.dumps({"nom": "Maison", "couleurs": {"principale": "#123456"},
                                                      "logo": "logo.svg", "logo_blanc": "logo.svg"}))
            (t / "logo.svg").write_text("<svg xmlns='http://www.w3.org/2000/svg'/>")
            (t / "latex" / "zapram-identite.tex").write_text("% identité")
            dirs = [settings.BASE_DIR / "static", ("themes", dossier)]
            with self.settings(PSA_THEME="maison", STATICFILES_DIRS=dirs):
                finders.get_finder.cache_clear()
                try:
                    actif = theme.theme_actif()
                    self.assertEqual(actif["couleurs"]["principale"], "#123456")
                    self.assertTrue(theme.chemin_local("logo").endswith("maison/logo.svg"))
                    self.assertEqual(theme.dossier_latex(), t / "latex")
                    self.assertIn(r"\def\psacouleurprincipale{123456}", theme.preambule_latex())
                    self.assertIn("themes/maison/logo", self.client.get("/connexion/").content.decode())
                finally:
                    finders.get_finder.cache_clear()

    def test_logo_anime_insere_dans_la_page(self):
        """Un thème avec symbole_anime et logo_blanc_anime : SVG insérés (sans métadonnées, masqués
        aux lecteurs d'écran) et script d'animation chargé ; le neutre n'en a pas."""
        import json
        import tempfile
        from pathlib import Path

        from django.contrib.staticfiles import finders

        self.assertNotIn("logo-anime", self.client.get("/connexion/").content.decode())
        svg = ('<?xml version="1.0"?><svg class="logo-anime" role="img" aria-label="X" viewBox="0 0 48 48">'
               '<title>Maison</title><rect class="zp-tuile"/><metadata>secret-c2pa</metadata></svg>')
        with tempfile.TemporaryDirectory() as dossier:
            t = Path(dossier) / "maison"
            t.mkdir()
            (t / "theme.json").write_text(json.dumps({"nom": "Maison", "symbole_anime": "s.svg",
                                                      "logo_blanc_anime": "s.svg"}))
            (t / "s.svg").write_text(svg)
            dirs = [settings.BASE_DIR / "static", ("themes", dossier)]
            with self.settings(PSA_THEME="maison", STATICFILES_DIRS=dirs):
                finders.get_finder.cache_clear()
                try:
                    insere = theme.theme_actif()["en_ligne"]["symbole_anime"]
                    self.assertTrue(insere.startswith('<svg class="logo-anime" viewBox="0 0 48 48" aria-hidden="true"'))
                    self.assertNotIn("secret-c2pa", insere)
                    self.assertNotIn("<title>", insere)
                    page = self.client.get("/connexion/").content.decode()
                    self.assertIn('<rect class="zp-tuile"/>', page)
                    self.assertIn("zapram/logo-anime.js", page)
                finally:
                    finders.get_finder.cache_clear()

    @override_settings(PSA_THEME="inconnu")
    def test_theme_inconnu_retombe_sur_le_neutre(self):
        self.assertEqual(theme.theme_actif()["code"], "neutre")
