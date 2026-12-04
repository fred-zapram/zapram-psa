"""Serveur de fichiers choisi à l'installation : Nextcloud, kDrive ou dossier local."""
import os
import tempfile
from unittest import mock
from urllib.error import HTTPError

from django.contrib.auth.models import User
from django.core.files.base import ContentFile
from django.test import SimpleTestCase, TestCase, override_settings

import fichiers
from fichiers.kdrive import KDriveStorage
from fichiers.local import StockageLocal
from fichiers.nextcloud import NextcloudStorage
from integrations.models import Integration
from integrations.registre import connecteur
from integrations_fichiers.connecteur import aligner_interrupteurs
from integrations_fichiers.verifications import verifier_serveur_fichiers

KDRIVE = {"SERVEUR_FICHIERS": "kdrive", "KDRIVE_ID": "123456", "KDRIVE_UTILISATEUR": "psa@exemple.fr",
          "KDRIVE_MOT_DE_PASSE": "x", "KDRIVE_DOSSIER": "Common documents", "KDRIVE_URL": ""}


def faux_serveur(appels, existants=()):
    """urlopen factice : note (méthode, URL) ; MKCOL sur un dossier de `existants` répond 405."""
    def urlopen(req, timeout):
        appels.append((req.get_method(), req.full_url))
        if req.get_method() == "MKCOL" and any(req.full_url.endswith(e) for e in existants):
            raise HTTPError(req.full_url, 405, "existe", {}, None)
        return mock.MagicMock()
    return urlopen


class ChoixDuServeur(SimpleTestCase):
    @override_settings(SERVEUR_FICHIERS="", NEXTCLOUD_URL="https://cloud.exemple.fr")
    def test_sans_choix_nextcloud_si_configure(self):
        """Installations existantes : rien à changer, Nextcloud reste le serveur."""
        self.assertEqual(fichiers.code_serveur(), "nextcloud")
        self.assertIsInstance(fichiers.stockage(), NextcloudStorage)
        self.assertEqual(fichiers.nom_serveur(), "Nextcloud")

    @override_settings(SERVEUR_FICHIERS="", NEXTCLOUD_URL="")
    def test_sans_choix_ni_nextcloud_dossier_local(self):
        self.assertEqual(fichiers.code_serveur(), "local")
        self.assertIsInstance(fichiers.stockage(), StockageLocal)
        self.assertIsNone(fichiers.stockage_distant())

    @override_settings(**KDRIVE, NEXTCLOUD_URL="https://cloud.exemple.fr")
    def test_kdrive_choisi_passe_avant_nextcloud(self):
        self.assertIsInstance(fichiers.stockage(), KDriveStorage)
        self.assertEqual(fichiers.nom_serveur(), "kDrive")

    @override_settings(SERVEUR_FICHIERS="ftp ")
    def test_choix_inconnu(self):
        with self.assertRaises(ValueError):
            fichiers.stockage()
        self.assertEqual([e.id for e in verifier_serveur_fichiers()], ["fichiers.E001"])

    @override_settings(**{**KDRIVE, "KDRIVE_ID": "", "KDRIVE_MOT_DE_PASSE": ""})
    def test_variables_manquantes_signalees(self):
        with mock.patch.dict(os.environ, {"KDRIVE_ID": "", "KDRIVE_MOT_DE_PASSE": ""}):
            erreurs = verifier_serveur_fichiers()
        self.assertEqual([e.id for e in erreurs], ["fichiers.E002"])
        self.assertIn("KDRIVE_ID", erreurs[0].msg)
        self.assertIn("KDRIVE_MOT_DE_PASSE", erreurs[0].msg)

    @override_settings(**KDRIVE)
    def test_kdrive_complet_sans_avertissement(self):
        self.assertEqual(verifier_serveur_fichiers(), [])

    def test_pieces_jointes_suivent_le_choix(self):
        from support.stockage import stockage_pieces_jointes
        with override_settings(**KDRIVE):
            self.assertIsInstance(stockage_pieces_jointes()._cible(), KDriveStorage)
        with override_settings(SERVEUR_FICHIERS="nextcloud", NEXTCLOUD_URL="https://cloud.exemple.fr"):
            self.assertIsInstance(stockage_pieces_jointes()._cible(), NextcloudStorage)

    @override_settings(SERVEUR_FICHIERS="", NEXTCLOUD_URL="https://cloud.exemple.fr")
    def test_choix_de_l_assistant(self):
        """L'assistant d'installation (s'il est là) passe avant NEXTCLOUD_URL ; « aucun » = dossier local."""
        with mock.patch("fichiers._choix_assistant", return_value="kdrive"):
            self.assertEqual(fichiers.code_serveur(), "kdrive")
        with mock.patch("fichiers._choix_assistant", return_value=""):
            self.assertEqual(fichiers.code_serveur(), "nextcloud")
        with override_settings(SERVEUR_FICHIERS="dropbox"), \
                mock.patch("fichiers._choix_assistant", return_value="kdrive"):
            self.assertEqual(fichiers.code_serveur(), "dropbox")

    def test_champ_fichier_suit_le_choix_a_chaque_operation(self):
        from support.models import PieceJointe
        champ = PieceJointe._meta.get_field("fichier")
        with override_settings(**KDRIVE):
            self.assertIsInstance(champ.storage._cible(), KDriveStorage)
        with override_settings(SERVEUR_FICHIERS="local"):
            self.assertIsInstance(champ.storage._cible(), StockageLocal)


@override_settings(**KDRIVE)
class KDrive(SimpleTestCase):
    def test_depot_dans_le_dossier_du_kdrive(self):
        appels = []
        with mock.patch("fichiers.webdav.urlopen", faux_serveur(appels, existants=("Common%20documents",))):
            KDriveStorage()._save("CLIENTS/CU2701-0001/Projets/D-1/a b.pdf", ContentFile(b"%PDF"))
        base = "https://123456.connect.kdrive.infomaniak.com/Common%20documents"
        self.assertEqual(appels[0], ("MKCOL", base))
        self.assertEqual([m for m, _ in appels], ["MKCOL"] * 5 + ["PUT"])
        self.assertEqual(appels[-1], ("PUT", base + "/CLIENTS/CU2701-0001/Projets/D-1/a%20b.pdf"))

    def test_dossier_existant_avec_un_autre_code_que_405(self):
        """Un serveur qui répond 409 ou 403 sur un dossier existant : on vérifie au lieu d'échouer."""
        appels = []

        def urlopen(req, timeout):
            appels.append(req.get_method())
            if req.get_method() == "MKCOL" and req.full_url.endswith("CLIENTS"):
                raise HTTPError(req.full_url, 403, "interdit", {}, None)
            return mock.MagicMock()

        with mock.patch("fichiers.webdav.urlopen", urlopen):
            KDriveStorage(dossier="")._save("CLIENTS/a.txt", ContentFile(b"x"))
        self.assertEqual(appels, ["MKCOL", "PROPFIND", "PUT"])

    def test_existe_et_absent(self):
        def urlopen(req, timeout):
            self.assertEqual(req.get_method(), "PROPFIND")
            if "absent" in req.full_url:
                raise HTTPError(req.full_url, 404, "absent", {}, None)
            return mock.MagicMock()

        with mock.patch("fichiers.webdav.urlopen", urlopen):
            s = KDriveStorage()
            self.assertTrue(s.exists("CLIENTS/present.pdf"))
            self.assertFalse(s.exists("CLIENTS/absent.pdf"))
            self.assertFalse(s.dossier_existe("CLIENTS/absent"))

    def test_deplacer_sans_ecraser(self):
        appels = []
        req_move = []

        def urlopen(req, timeout):
            appels.append(req.get_method())
            if req.get_method() == "MOVE":
                req_move.append(req)
            if req.get_method() == "MKCOL":
                raise HTTPError(req.full_url, 405, "existe", {}, None)
            return mock.MagicMock()

        with mock.patch("fichiers.webdav.urlopen", urlopen):
            KDriveStorage().deplacer("CLIENTS/DUVAL", "CLIENTS/CU2701-0001")
        self.assertEqual(appels[-1], "MOVE")
        self.assertEqual(req_move[0].get_header("Overwrite"), "F")
        self.assertEqual(req_move[0].get_header("Destination"),
                         "https://123456.connect.kdrive.infomaniak.com/Common%20documents/CLIENTS/CU2701-0001")

    def test_tester_mot_de_passe_refuse(self):
        def urlopen(req, timeout):
            raise HTTPError(req.full_url, 401, "non", {}, None)

        with mock.patch("fichiers.webdav.urlopen", urlopen), self.assertRaisesMessage(ConnectionError, "401"):
            KDriveStorage().tester()

    def test_tester_ok(self):
        with mock.patch("fichiers.webdav.urlopen", faux_serveur([])):
            self.assertEqual(KDriveStorage().tester("CLIENTS"),
                             "Connecté à 123456.connect.kdrive.infomaniak.com (psa@exemple.fr).")


class DossierLocal(SimpleTestCase):
    def test_deplacer_et_dossier_existe(self):
        with tempfile.TemporaryDirectory() as racine:
            s = StockageLocal(location=racine)
            s.save("CLIENTS/DUVAL/a.txt", ContentFile(b"x"))
            self.assertTrue(s.dossier_existe("CLIENTS/DUVAL"))
            s.deplacer("CLIENTS/DUVAL", "CLIENTS/CU2701-0001")
            self.assertFalse(s.dossier_existe("CLIENTS/DUVAL"))
            self.assertTrue(s.exists("CLIENTS/CU2701-0001/a.txt"))
            s.save("CLIENTS/DUVAL/b.txt", ContentFile(b"y"))
            with self.assertRaises(FileExistsError):
                s.deplacer("CLIENTS/DUVAL", "CLIENTS/CU2701-0001")


class CartesMarketplace(TestCase):
    @override_settings(**KDRIVE)
    def test_interrupteurs_suivent_le_choix(self):
        aligner_interrupteurs()
        self.assertTrue(Integration.objects.get(code="fichiers_kdrive").active)
        self.assertFalse(Integration.objects.get(code="fichiers_nextcloud").active)

    @override_settings(**KDRIVE)
    def test_carte_non_choisie_ne_s_active_pas(self):
        nextcloud, kdrive = connecteur("fichiers_nextcloud"), connecteur("fichiers_kdrive")
        self.assertIn("SERVEUR_FICHIERS=nextcloud", nextcloud.manquants()[0])
        with mock.patch.dict(os.environ, {"KDRIVE_MOT_DE_PASSE": "x"}):
            self.assertEqual(kdrive.manquants(), [])
        with mock.patch.dict(os.environ, {"KDRIVE_MOT_DE_PASSE": ""}):
            self.assertEqual(kdrive.manquants(), ["Mot de passe d'application"])

    @override_settings(**KDRIVE)
    def test_test_de_connexion(self):
        with mock.patch("fichiers.webdav.urlopen", faux_serveur([])):
            self.assertIn("Connecté à 123456.connect.kdrive.infomaniak.com",
                          connecteur("fichiers_kdrive").tester_connexion())

    @override_settings(**KDRIVE)
    def test_page_des_integrations(self):
        admin = User.objects.create_superuser("admin", "admin@exemple.fr", "x")
        self.client.force_login(admin)
        r = self.client.get("/reglages/integrations/")
        self.assertContains(r, "Serveur de fichiers")
        self.assertContains(r, "kDrive")
        r = self.client.get("/reglages/integrations/fichiers_kdrive/")
        self.assertContains(r, "KDRIVE_MOT_DE_PASSE")
