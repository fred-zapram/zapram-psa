import os
from datetime import timedelta
from io import StringIO
from unittest import mock

from django.contrib.auth.models import User
from django.core.management import call_command
from django.test import TestCase, override_settings
from django.urls import clear_url_caches
from django.utils import timezone

from clients.models import Client
from droits.models import GroupeAuthentik
from integrations import registre
from integrations.base import Connecteur, ErreurConfiguration, ErreurConnecteur
from integrations.execution import a_lancer, lancer, tester
from integrations.models import Integration, JournalSynchro, LienExterne
from integrations.tests.outils import ConnecteurFactice

SECRET = {"INTEGRATION_FACTICE_JETON": "jeton-de-test"}


def recharger_urls():
    """integrations.urls est construit à l'import : le recharger maintenant que le factice est enregistré."""
    import importlib
    import sys
    for nom in ("integrations.urls", "config.urls"):
        if nom in sys.modules:
            importlib.reload(sys.modules[nom])
    clear_url_caches()


def configurer(active=False, **reglages):
    i, _ = Integration.objects.get_or_create(code="factice")
    i.reglages = {"url_api": "https://api.exemple.fr", **reglages}
    i.active = active
    i.save()
    return ConnecteurFactice(i)


class Base(TestCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        recharger_urls()

    def setUp(self):
        ConnecteurFactice.panne = False
        ConnecteurFactice.appels = []


class RegistreTests(Base):
    def test_enregistre_et_etat(self):
        self.assertIn(ConnecteurFactice, registre.classes())
        self.assertFalse(registre.est_actif("factice"))
        self.assertIsNone(registre.actif("factice"))
        configurer(active=True)
        self.assertTrue(registre.est_actif("factice"))
        self.assertEqual(registre.actif("factice").code, "factice")
        self.assertEqual([c.code for c in registre.actifs()], ["factice"])
        self.assertFalse(registre.est_actif("inconnu"))

    def test_code_invalide_ou_double(self):
        class Mauvais(Connecteur):
            code, nom = "Pas bon", "x"
        with self.assertRaises(ValueError):
            registre.enregistrer(Mauvais)

        class Double(Connecteur):
            code, nom = "factice", "Autre"
        with self.assertRaises(ValueError):
            registre.enregistrer(Double)


class ConnecteurTests(Base):
    def test_reglages_et_defauts(self):
        c = configurer()
        self.assertEqual(c.reglage("url_api"), "https://api.exemple.fr")
        self.assertEqual(c.reglage("compte"), "principal")

    def test_secret_lu_dans_l_environnement_seulement(self):
        c = configurer()
        self.assertEqual(c.variable_secret(c.secrets[0]), "INTEGRATION_FACTICE_JETON")
        self.assertEqual(c.fichier_coffre(c.secrets[0]), "psa-factice-jeton.txt")
        with mock.patch.dict(os.environ, {}, clear=False):
            os.environ.pop("INTEGRATION_FACTICE_JETON", None)
            with self.assertRaises(ErreurConfiguration):
                c.secret("jeton")
            self.assertEqual(c.manquants(), ["Jeton d'API"])
        with mock.patch.dict(os.environ, SECRET):
            self.assertEqual(c.secret("jeton"), "jeton-de-test")
            self.assertEqual(c.manquants(), [])

    def test_requete_traduit_les_erreurs(self):
        import urllib.error
        c = configurer()
        erreur = urllib.error.HTTPError("https://x", 401, "Unauthorized", {}, None)
        erreur.read = lambda: b"<h1>Bad token</h1>"
        with mock.patch("urllib.request.urlopen", side_effect=erreur):
            with self.assertRaisesRegex(ErreurConnecteur, "refuse l'accès \\(401\\).*Bad token"):
                c.requete("GET", "https://x")
        with mock.patch("urllib.request.urlopen", side_effect=urllib.error.URLError("timed out")):
            with self.assertRaisesRegex(ErreurConnecteur, "ne répond pas"):
                c.requete("GET", "https://x")

    def test_requete_json(self):
        c = configurer()
        reponse = mock.MagicMock()
        reponse.__enter__.return_value.read.return_value = b'{"ok": true}'
        with mock.patch("urllib.request.urlopen", return_value=reponse) as appel:
            self.assertEqual(c.requete("POST", "https://x/a", jeton="t", params={"p": 1}, json_corps={"a": 1}), {"ok": True})
        demande = appel.call_args[0][0]
        self.assertEqual(demande.full_url, "https://x/a?p=1")
        self.assertEqual(demande.get_header("Authorization"), "Bearer t")


@mock.patch.dict(os.environ, SECRET)
class ExecutionTests(Base):
    def test_test_de_connexion(self):
        c = configurer()
        ok, message = tester(c)
        self.assertTrue(ok)
        self.assertEqual(message, "Connecté à https://api.exemple.fr.")
        c.integration.refresh_from_db()
        self.assertEqual(c.integration.statut, "ok")
        ConnecteurFactice.panne = True
        ok, message = tester(c)
        self.assertFalse(ok)
        self.assertEqual(Integration.objects.get(code="factice").statut, "erreur")
        self.assertEqual(JournalSynchro.objects.filter(action="test").count(), 2)

    def test_synchro_refusee_si_desactive(self):
        c = configurer(active=False)
        j = lancer(c, "clients")
        self.assertEqual(j.statut, "erreur")
        self.assertIn("désactivé", j.message)
        self.assertEqual(ConnecteurFactice.appels, [])

    def test_synchro_journal(self):
        c = configurer(active=True)
        j = lancer(c, "clients")
        self.assertEqual((j.statut, j.crees, j.mis_a_jour), ("ok", 2, 1))
        self.assertEqual(j.message, "2 créés, 1 mis à jour")
        j = lancer(c, "factures")
        self.assertEqual((j.statut, j.erreurs, j.sens), ("partiel", 1, "sortant"))
        self.assertEqual(j.details, [{"genre": "erreur", "texte": "Facture F-1 refusée."}])
        ConnecteurFactice.panne = True
        j = lancer(c, "clients")
        self.assertEqual((j.statut, j.message), ("erreur", "Panne pendant la synchro."))
        self.assertEqual(Integration.objects.get(code="factice").statut, "erreur")

    def test_exception_inattendue_contenue(self):
        c = configurer(active=True)
        with mock.patch.object(ConnecteurFactice, "synchroniser", side_effect=KeyError("x")):
            j = lancer(c, "clients")
        self.assertEqual(j.statut, "erreur")
        self.assertIn("KeyError", j.message)

    def test_pas_deux_fois_en_meme_temps(self):
        c = configurer(active=True)
        JournalSynchro.objects.create(integration=c.integration, action="clients", statut="en_cours")
        j = lancer(c, "clients")
        self.assertIn("déjà en cours", j.message)
        self.assertEqual(ConnecteurFactice.appels, [])

    def test_a_lancer_selon_intervalle(self):
        c = configurer(active=True)
        self.assertEqual(a_lancer(c), ["clients"])  # « factures » est à la demande
        lancer(c, "clients")
        self.assertEqual(a_lancer(c), [])
        self.assertEqual(a_lancer(c, timezone.now() + timedelta(minutes=59)), ["clients"])

    def test_commande_planifiee(self):
        configurer(active=True)
        sortie = StringIO()
        call_command("integrations_synchroniser", stdout=sortie)
        self.assertIn("factice/clients : Réussie", sortie.getvalue())
        self.assertEqual(JournalSynchro.objects.get(action="clients").origine, "planifie")
        call_command("integrations_synchroniser", stdout=StringIO())
        self.assertEqual(ConnecteurFactice.appels, ["clients"])  # pas encore dû
        call_command("integrations_synchroniser", "factice", "--action", "factures", stdout=StringIO())
        self.assertEqual(ConnecteurFactice.appels, ["clients", "factures"])


@mock.patch.dict(os.environ, SECRET)
@override_settings(INTEGRATIONS_SYNCHRO_EN_FOND=False)
class EcransTests(Base):
    def setUp(self):
        super().setUp()
        self.admin = User.objects.create_user("admin", password="x", is_staff=True, is_superuser=True)
        self.jp = User.objects.create_user("jp", password="x", is_staff=True)
        self.client.force_login(self.admin)

    def test_reserve_aux_administrateurs(self):
        self.client.force_login(self.jp)
        self.assertEqual(self.client.get("/reglages/integrations/").status_code, 403)
        self.assertEqual(self.client.get("/reglages/integrations/factice/").status_code, 403)
        self.assertNotContains(self.client.get("/"), "Intégrations")

    def test_liste(self):
        r = self.client.get("/reglages/integrations/")
        self.assertContains(r, "Factice")
        self.assertContains(r, 'role="switch"')
        self.assertContains(r, "Désactivé")
        self.assertContains(self.client.get("/"), 'data-libelle="Intégrations"')

    def test_liste_rangee_par_theme(self):
        from integrations.registre import classe
        from integrations.themes import theme_de
        self.assertEqual(theme_de(classe("rustdesk")()).titre, "Support et parc informatique")
        self.assertEqual(theme_de(classe("pennylane")()).titre, "Commerce")
        self.assertEqual(theme_de(classe("tdsynnex")()).titre, "Produits et services")
        r = self.client.get("/reglages/integrations/")
        contenu = r.content.decode()
        titres = ["Support et parc informatique", "Commerce", "Produits et services"]
        positions = [contenu.index(f">{t} <") for t in titres]
        self.assertEqual(positions, sorted(positions))
        self.assertLess(contenu.index("RustDesk"), contenu.index("Pennylane"))
        self.assertLess(contenu.index("Pennylane"), contenu.index("TD SYNNEX"))

    def test_liste_filtres(self):
        Integration.objects.update_or_create(code="unifi", defaults={"active": True})
        r = self.client.get("/reglages/integrations/?vue=actifs")
        self.assertContains(r, "UniFi")
        self.assertNotContains(r, "Pennylane")
        r = self.client.get("/reglages/integrations/?q=grossiste")
        self.assertContains(r, "TD SYNNEX")
        self.assertNotContains(r, "Datto RMM")
        self.assertContains(self.client.get("/reglages/integrations/?q=zzz"), "Aucune intégration ne correspond")

    def test_activation_refusee_si_incomplet(self):
        os.environ.pop("INTEGRATION_FACTICE_JETON")
        configurer()
        r = self.client.post("/reglages/integrations/factice/interrupteur/", {"active": "1"}, follow=True)
        self.assertContains(r, "ne peut pas s&#x27;activer")
        self.assertFalse(Integration.objects.get(code="factice").active)

    def test_activer_teste_et_journalise(self):
        configurer()
        r = self.client.post("/reglages/integrations/factice/interrupteur/", {"active": "1", "suite": "liste"}, follow=True)
        self.assertRedirects(r, "/reglages/integrations/")
        self.assertContains(r, "Factice activé. Connecté à https://api.exemple.fr.")
        i = Integration.objects.get(code="factice")
        self.assertTrue(i.active)
        self.assertEqual(i.statut, "ok")
        self.assertEqual(i.modifie_par, self.admin)
        self.assertTrue(JournalSynchro.objects.filter(action="etat", libelle="Activé").exists())
        self.client.post("/reglages/integrations/factice/interrupteur/", {"active": "0"})
        self.assertFalse(Integration.objects.get(code="factice").active)

    def test_fiche_reglages_secrets_jamais_affiches(self):
        configurer()
        r = self.client.get("/reglages/integrations/factice/")
        self.assertContains(r, "INTEGRATION_FACTICE_JETON")
        self.assertContains(r, "psa-factice-jeton.txt")
        self.assertContains(r, "Présent")
        self.assertNotContains(r, "jeton-de-test")
        r = self.client.post("/reglages/integrations/factice/", {"url_api": "https://autre.exemple.fr", "compte": "", "annuaire": "on"})
        self.assertRedirects(r, "/reglages/integrations/factice/")
        i = Integration.objects.get(code="factice")
        self.assertEqual(i.reglages["url_api"], "https://autre.exemple.fr")
        self.assertIs(i.reglages["annuaire"], True)
        self.assertNotIn("jeton", i.reglages)
        r = self.client.post("/reglages/integrations/factice/", {"url_api": "pas une adresse"})
        self.assertEqual(r.status_code, 200)
        self.assertContains(r, "Réglages à corriger")

    def test_boutons_tester_et_synchroniser(self):
        configurer(active=True)
        r = self.client.post("/reglages/integrations/factice/tester/", follow=True)
        self.assertContains(r, "Connecté à https://api.exemple.fr.")
        r = self.client.post("/reglages/integrations/factice/synchroniser/clients/", follow=True)
        self.assertContains(r, "Clients : 2 créés, 1 mis à jour")
        j = JournalSynchro.objects.get(action="clients")
        self.assertEqual((j.par, j.origine), (self.admin, "manuel"))
        r = self.client.get(f"/reglages/integrations/factice/journal/{j.pk}/")
        self.assertContains(r, "2 créés")
        self.assertEqual(self.client.post("/reglages/integrations/factice/synchroniser/inconnue/").status_code, 404)
        self.assertEqual(self.client.get("/reglages/integrations/inconnu/").status_code, 404)

    def test_ecrans_du_connecteur_selon_interrupteur_et_module(self):
        configurer(active=False)
        self.client.force_login(self.jp)
        self.assertEqual(self.client.get("/integrations/factice/").status_code, 404)
        configurer(active=True)
        self.assertEqual(self.client.get("/integrations/factice/").status_code, 403)  # module Support fermé
        GroupeAuthentik.objects.get_or_create(nom="IT")[0].membres.add(self.jp)
        r = self.client.get("/integrations/factice/")
        self.assertEqual((r.status_code, r.content.decode()), (200, "écran factice"))

    def test_panneau_fiche_client(self):
        c = Client.objects.create(nom="Menuiserie Duval", statut="client")
        sans = Client.objects.create(nom="Sans panneau", statut="client")
        self.assertNotContains(self.client.get(f"/clients/{c.pk}/"), "Panneau factice")
        configurer(active=True)
        self.assertContains(self.client.get(f"/clients/{c.pk}/"), "Panneau factice de Menuiserie Duval")
        self.assertNotContains(self.client.get(f"/clients/{sans.pk}/"), "Panneau factice")
        self.client.force_login(self.jp)  # pas dans IT : pas de panneau
        self.assertNotContains(self.client.get(f"/clients/{c.pk}/"), "Panneau factice")
        self.client.force_login(self.admin)
        with mock.patch.object(ConnecteurFactice, "contexte_client", side_effect=RuntimeError):
            r = self.client.get(f"/clients/{c.pk}/")
        self.assertContains(r, "n'a pas pu s'afficher")


class LienExterneTests(TestCase):
    def test_unique_par_integration_genre_id(self):
        from django.db import IntegrityError
        c = Client.objects.create(nom="Duval", statut="client")
        LienExterne.objects.create(integration="unifi", genre="site", id_externe="abc", client=c)
        LienExterne.objects.create(integration="datto", genre="site", id_externe="abc")
        with self.assertRaises(IntegrityError):
            LienExterne.objects.create(integration="unifi", genre="site", id_externe="abc")
