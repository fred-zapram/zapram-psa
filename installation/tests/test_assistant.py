"""Assistant d'installation : premier lancement, étapes faites ou passées, charte, options."""
from django.contrib.auth.models import User
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase, override_settings

from config import theme
from installation.models import Installation, Logo
from installation.options import option_active, options_actives
from installation.technos import choix

SVG = b"<svg xmlns='http://www.w3.org/2000/svg' viewBox='0 0 10 10'><rect width='10' height='10'/></svg>"
PNG = b"\x89PNG\r\n\x1a\n" + b"\x00" * 32


class Base(TestCase):
    def setUp(self):
        theme._lire.cache_clear()
        self.admin = User.objects.create_user("admin", password="x", is_staff=True, is_superuser=True)
        self.client.force_login(self.admin)

    def etape(self, code, **donnees):
        return self.client.post(f"/reglages/installation/{code}/", donnees)


@override_settings(PSA_ASSISTANT=True)
class PremierLancementTests(Base):
    def test_administrateur_envoye_sur_l_assistant(self):
        self.assertRedirects(self.client.get("/"), "/reglages/installation/societe/")

    def test_membre_de_l_equipe_non_administrateur_n_est_pas_redirige(self):
        User.objects.create_user("tech", password="x", is_staff=True)
        self.client.force_login(User.objects.get(username="tech"))
        self.assertEqual(self.client.get("/").status_code, 200)
        self.assertEqual(self.client.get("/reglages/installation/").status_code, 403)

    def test_desactive_par_l_environnement(self):
        with self.settings(PSA_ASSISTANT=False):
            self.assertEqual(self.client.get("/").status_code, 200)

    def test_assistant_ouvert_mais_pas_fini_rappel_sur_le_tableau_de_bord(self):
        self.client.get("/reglages/installation/societe/")
        page = self.client.get("/")
        self.assertEqual(page.status_code, 200)
        self.assertContains(page, "Installation à terminer")

    def test_terminer_plus_tard(self):
        self.client.post("/reglages/installation/plus-tard/")
        page = self.client.get("/")
        self.assertEqual(page.status_code, 200)
        self.assertNotContains(page, "Installation à terminer")


class EtapesTests(Base):
    def test_parcours_complet_avec_etapes_passees(self):
        r = self.etape("societe", societe_nom="Exemple Conseil", sigle="EXC")
        self.assertRedirects(r, "/reglages/installation/charte/")
        r = self.etape("charte", passer="1")
        self.assertRedirects(r, "/reglages/installation/identite/")
        self.assertRedirects(self.etape("identite", identite="authentik"), "/reglages/installation/proxy/")
        self.assertRedirects(self.etape("proxy", passer="1"), "/reglages/installation/agenda/")
        self.assertRedirects(self.etape("agenda", rdv="caldiy", agenda="nextcloud"),
                             "/reglages/installation/fichiers/")
        self.assertRedirects(self.etape("fichiers", fichiers="kdrive"), "/reglages/installation/options/")
        self.assertRedirects(self.etape("options", options=["contrats_recurrents"]), "/reglages/installation/fin/")
        fin = self.client.get("/reglages/installation/fin/")
        self.assertContains(fin, "Passé · compléter", count=2)
        self.assertRedirects(self.client.post("/reglages/installation/fin/"), "/", fetch_redirect_response=False)

        i = Installation.courante()
        self.assertIsNotNone(i.termine_le)
        self.assertEqual(i.etapes, {"societe": "fait", "charte": "passe", "identite": "fait", "proxy": "passe",
                                    "agenda": "fait", "fichiers": "fait", "options": "fait"})
        self.assertEqual(i.technos, {"identite": "authentik", "rdv": "caldiy", "agenda": "nextcloud",
                                     "fichiers": "kdrive"})
        recap = self.client.get("/reglages/installation/")
        self.assertContains(recap, "2 étapes à compléter")

    def test_revenir_plus_tard_sur_une_etape_passee(self):
        self.etape("proxy", passer="1")
        r = self.client.post("/reglages/installation/proxy/", {"proxy": "traefik", "retour": "recap"})
        self.assertRedirects(r, "/reglages/installation/")
        self.assertEqual(Installation.courante().etapes["proxy"], "fait")

    def test_passer_ne_defait_pas_une_etape_faite(self):
        self.etape("proxy", proxy="caddy")
        self.etape("proxy", passer="1")
        i = Installation.courante()
        self.assertEqual(i.etapes["proxy"], "fait")
        self.assertEqual(i.technos["proxy"], "caddy")

    def test_choix_obligatoire_sauf_pour_passer(self):
        r = self.etape("fichiers")
        self.assertEqual(r.status_code, 200)
        self.assertContains(r, "passez l&#x27;étape")

    def test_choix_inconnu_refuse(self):
        self.assertEqual(self.etape("fichiers", fichiers="disquette").status_code, 200)
        self.assertIsNone(Installation.courante().technos.get("fichiers"))

    def test_etape_inconnue(self):
        self.assertEqual(self.client.get("/reglages/installation/rien/").status_code, 404)

    def test_serveurs_de_fichiers_proposes_dans_l_ordre(self):
        page = self.client.get("/reglages/installation/fichiers/").content.decode()
        noms = ["Nextcloud", "Infomaniak kDrive", "Dropbox", "NAS Synology (SMB)", "Google Drive", "OneDrive"]
        positions = [page.index(n) for n in noms]
        self.assertEqual(positions, sorted(positions))

    def test_fournisseur_de_fichiers_disponible_quand_son_connecteur_est_livre(self):
        import sys
        import types

        from installation.catalogue import FICHIERS
        kdrive = FICHIERS.par_code("kdrive")
        faux = types.ModuleType("fichiers")
        faux.FOURNISSEURS = {"nextcloud": None, "kdrive": None}
        avant = sys.modules.get("fichiers")
        sys.modules["fichiers"] = faux
        try:
            self.assertFalse(kdrive.prevu)
            self.assertTrue(FICHIERS.par_code("dropbox").prevu)
            self.assertContains(self.client.get("/reglages/installation/fichiers/"), "KDRIVE_ID")
        finally:
            if avant is None:
                del sys.modules["fichiers"]
            else:
                sys.modules["fichiers"] = avant
        self.assertEqual(kdrive.prevu, not __import__("installation.catalogue", fromlist=["x"])
                         ._fournisseur_fichiers("kdrive"))

    def test_ecrans_reserves_aux_administrateurs(self):
        self.client.logout()
        r = self.client.get("/reglages/installation/")
        self.assertEqual(r.status_code, 302)
        self.assertNotIn("/reglages/installation/", r["Location"].split("?")[0])


class SocieteEtCharteTests(Base):
    def test_nom_et_sigle_partout(self):
        self.etape("societe", societe_nom="Exemple Conseil", sigle="EXC")
        self.assertEqual(theme.societe_nom(), "Exemple Conseil")
        self.client.logout()
        page = self.client.get("/connexion/").content.decode()
        self.assertIn("Exemple Conseil", page)

    def test_nom_vide_garde_l_environnement(self):
        Installation.obtenir()
        with self.settings(PSA_SOCIETE_NOM="Depuis le serveur"):
            self.assertEqual(theme.societe_nom(), "Depuis le serveur")

    def test_couleurs_et_logo_importes(self):
        r = self.client.post("/reglages/installation/charte/", {
            "couleur_principale": "#d92b7e", "couleur_nuit": "#101820",
            "logo_logo_blanc": SimpleUploadedFile("blanc.svg", SVG, content_type="image/svg+xml"),
            "logo_icone": SimpleUploadedFile("icone.png", PNG, content_type="image/png"),
        })
        self.assertEqual(r.status_code, 302)
        t = theme.theme_actif()
        self.assertEqual(t["couleurs"]["principale"], "#D92B7E")
        self.assertEqual(t["couleurs"]["ciel"], theme.COULEURS_NEUTRES["ciel"])
        self.assertEqual(set(t["televerses"]), {"logo_blanc", "icone"})

        self.client.logout()
        page = self.client.get("/connexion/").content.decode()
        self.assertIn("--klein: #D92B7E", page)
        logo = Logo.objects.get(cle="logo_blanc")
        url = f"/installation/logo/logo_blanc/?v={logo.empreinte}"
        self.assertIn(url, page)
        reponse = self.client.get(url)
        self.assertEqual(reponse.status_code, 200)
        self.assertEqual(reponse["Content-Type"], "image/svg+xml")
        self.assertIn("sandbox", reponse["Content-Security-Policy"])
        self.assertIn("immutable", reponse["Cache-Control"])
        self.assertEqual(self.client.get(url, HTTP_IF_NONE_MATCH=f'"{logo.empreinte}"').status_code, 304)
        # Portail client : même logo, servi sur son propre nom d'hôte.
        with self.settings(ALLOWED_HOSTS=["support.exemple.fr", "testserver"]):
            portail = self.client.get(url, HTTP_HOST="support.exemple.fr")
            self.assertEqual(portail.status_code, 200)
        # Les PDF lisent le fichier sur disque.
        chemin = theme.chemin_local("logo_blanc")
        with open(chemin, "rb") as f:
            self.assertEqual(f.read(), SVG)

    def test_retirer_un_logo(self):
        self.client.post("/reglages/installation/charte/", {
            "logo_logo": SimpleUploadedFile("logo.svg", SVG)})
        self.assertTrue(Logo.objects.filter(cle="logo").exists())
        self.client.post("/reglages/installation/charte/", {"retirer_logo": "on"})
        self.assertFalse(Logo.objects.filter(cle="logo").exists())

    def test_svg_avec_script_refuse(self):
        piege = b"<svg xmlns='http://www.w3.org/2000/svg'><script>alert(1)</script></svg>"
        r = self.client.post("/reglages/installation/charte/", {"logo_logo": SimpleUploadedFile("x.svg", piege)})
        self.assertEqual(r.status_code, 200)
        self.assertContains(r, "script")
        self.assertFalse(Logo.objects.exists())

    def test_fichier_qui_n_est_pas_une_image_refuse(self):
        r = self.client.post("/reglages/installation/charte/", {
            "logo_logo": SimpleUploadedFile("logo.png", b"MZ\x90\x00 pas une image")})
        self.assertContains(r, "Format non reconnu")
        self.assertFalse(Logo.objects.exists())

    def test_couleur_invalide(self):
        r = self.client.post("/reglages/installation/charte/", {"couleur_principale": "rouge"})
        self.assertContains(r, "#RRVVBB")

    def test_logo_absent(self):
        self.assertEqual(self.client.get("/installation/logo/logo/").status_code, 404)


class OptionsTests(Base):
    @override_settings(PSA_OPTIONS=frozenset())
    def test_option_cochee_dans_l_assistant(self):
        self.assertFalse(option_active("achats_stock"))
        self.etape("options", options=["achats_stock"])
        self.assertTrue(option_active("achats_stock"))

    @override_settings(PSA_OPTIONS=frozenset())
    def test_option_requise_ajoutee(self):
        self.etape("options", options=["controle_parc"])
        self.assertEqual(options_actives(), {"controle_parc", "contrats_recurrents"})

    @override_settings(PSA_OPTIONS=frozenset({"pennylane"}))
    def test_option_de_l_environnement_imposee(self):
        self.etape("options", options=[])
        self.assertTrue(option_active("pennylane"))
        page = self.client.get("/reglages/installation/options/")
        self.assertContains(page, "imposée par PSA_OPTIONS")

    def test_sans_reglage_psa_options(self):
        """Avant l'arrivée de PSA_OPTIONS dans config/settings.py : la variable est lue directement."""
        from django.conf import settings
        with self.settings():
            if hasattr(settings, "PSA_OPTIONS"):
                del settings.PSA_OPTIONS
            self.assertEqual(options_actives(), frozenset())


class TechnosTests(Base):
    def test_choix_de_l_assistant_puis_detection(self):
        with self.settings(NEXTCLOUD_URL="https://cloud.exemple.fr"):
            self.assertEqual(choix("fichiers"), "nextcloud")
            self.etape("fichiers", fichiers="kdrive")
            self.assertEqual(choix("fichiers"), "kdrive")
        with self.settings(NEXTCLOUD_URL=""):
            Installation.objects.all().delete()
            self.assertEqual(choix("fichiers"), "")

    def test_fournisseur_d_identite_detecte(self):
        with self.settings(OIDC_ACTIVE=True,
                           OIDC_OP_AUTHORIZATION_ENDPOINT="https://idp.exemple.fr/application/o/authorize/"):
            self.assertEqual(choix("identite"), "authentik")
            page = self.client.get("/reglages/installation/identite/")
            self.assertContains(page, "Détecté sur le serveur : <b>Authentik</b>", html=False)
