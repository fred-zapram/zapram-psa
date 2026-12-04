"""Dropbox, OneDrive, Google Drive et SMB : appels simulés, sans réseau."""
import json
import os
import tempfile
from unittest import mock
from urllib.error import HTTPError
from io import BytesIO

from django.core.files.base import ContentFile
from django.test import SimpleTestCase, override_settings

import fichiers
from fichiers.dropbox import DropboxStorage
from fichiers.google_drive import GoogleDriveStorage
from fichiers.onedrive import OneDriveStorage
from fichiers.smb import SMBStorage


class Reponse:
    def __init__(self, corps=b"", status=200):
        self.status, self.headers = status, {}
        self._corps = corps if isinstance(corps, bytes) else json.dumps(corps).encode()

    def read(self):
        return self._corps

    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False


class FauxServeur:
    """Répond selon une liste de (méthode, morceau d'URL, réponse) ; une réponse int = erreur HTTP."""

    def __init__(self, regles):
        self.regles, self.appels = regles, []

    def __call__(self, req, timeout):
        corps = req.data
        self.appels.append((req.get_method(), req.full_url, dict(req.header_items()), corps))
        for methode, morceau, reponse in self.regles:
            if req.get_method() == methode and morceau in req.full_url:
                if isinstance(reponse, tuple):
                    code, texte = reponse
                    raise HTTPError(req.full_url, code, "erreur", {}, BytesIO(texte.encode()))
                return Reponse(reponse(req) if callable(reponse) else reponse)
        raise AssertionError(f"Appel inattendu : {req.get_method()} {req.full_url}")

    def methodes(self):
        return [(m, u.split("?")[0]) for m, u, _, _ in self.appels]


def patcher(serveur):
    return mock.patch("fichiers.api.urllib.request.urlopen", serveur)


DROPBOX = {"SERVEUR_FICHIERS": "dropbox", "DROPBOX_CLE_APP": "cle", "DROPBOX_SECRET_APP": "s",
           "DROPBOX_JETON_RENOUVELLEMENT": "r", "DROPBOX_DOSSIER": "PSA"}
JETON = ("POST", "oauth2", {"access_token": "acces", "expires_in": 14400})


@override_settings(**DROPBOX)
class Dropbox(SimpleTestCase):
    def test_choisi(self):
        self.assertIsInstance(fichiers.stockage(), DropboxStorage)
        self.assertEqual(fichiers.variables_manquantes(fichiers.fournisseur()), [])

    def test_envoi_avec_accents_et_jeton_reutilise(self):
        s = FauxServeur([JETON, ("POST", "files/upload", {"name": "a"}),
                         ("POST", "get_metadata", (409, '{"error_summary": "path/not_found/"}'))])
        with patcher(s):
            d = DropboxStorage()
            d.save("CLIENTS/CU2701-0001/Projets/Récap été.pdf", ContentFile(b"%PDF"))
            d.save("CLIENTS/CU2701-0001/b.pdf", ContentFile(b"%PDF"))
        self.assertEqual([u for _, u in s.methodes()].count("https://api.dropboxapi.com/oauth2/token"), 1)
        _, url, tetes, corps = next(a for a in s.appels if "files/upload" in a[1])
        arg = tetes["Dropbox-api-arg"]
        self.assertTrue(arg.isascii())
        self.assertEqual(json.loads(arg)["path"], "/PSA/CLIENTS/CU2701-0001/Projets/Récap été.pdf")
        self.assertEqual(tetes["Authorization"], "Bearer acces")
        self.assertEqual(corps, b"%PDF")

    def test_existe_absent_et_dossier(self):
        def meta(req):
            chemin = json.loads(req.data)["path"]
            if "absent" in chemin:
                raise HTTPError(req.full_url, 409, "x", {}, BytesIO(b'{"error_summary": "path/not_found/"}'))
            return {".tag": "folder"} if chemin.endswith("CU2701-0001") else {".tag": "file", "size": 12}
        s = FauxServeur([JETON, ("POST", "get_metadata", meta)])
        with patcher(s):
            d = DropboxStorage()
            self.assertFalse(d.exists("CLIENTS/absent.pdf"))
            self.assertTrue(d.dossier_existe("CLIENTS/CU2701-0001"))
            self.assertEqual(d.size("CLIENTS/a.pdf"), 12)

    def test_deplacer_sans_ecraser(self):
        s = FauxServeur([JETON, ("POST", "get_metadata", {".tag": "folder"})])
        with patcher(s), self.assertRaises(FileExistsError):
            DropboxStorage().deplacer("CLIENTS/DUVAL", "CLIENTS/CU2701-0001")
        self.assertNotIn("move_v2", " ".join(u for _, u in s.methodes()))

    def test_supprimer_absent_ne_dit_rien(self):
        s = FauxServeur([JETON, ("POST", "delete_v2", (409, '{"error_summary": "path_lookup/not_found/"}'))])
        with patcher(s):
            DropboxStorage().delete("CLIENTS/absent.pdf")

    def test_tester(self):
        s = FauxServeur([JETON, ("POST", "get_current_account", {"email": "psa@exemple.fr"}),
                         ("POST", "get_metadata", {".tag": "folder"})])
        with patcher(s):
            self.assertEqual(DropboxStorage().tester("CLIENTS"), "Connecté au Dropbox de psa@exemple.fr.")

    def test_jeton_refuse(self):
        s = FauxServeur([("POST", "oauth2", (400, '{"error": "invalid_grant"}'))])
        with patcher(s), self.assertRaisesMessage(ConnectionError, "invalid_grant"):
            DropboxStorage().tester()


ONEDRIVE = {"SERVEUR_FICHIERS": "onedrive", "ONEDRIVE_LOCATAIRE": "t", "ONEDRIVE_CLIENT_ID": "c",
            "ONEDRIVE_SECRET_CLIENT": "s", "ONEDRIVE_UTILISATEUR": "psa@exemple.fr", "ONEDRIVE_LECTEUR": "",
            "ONEDRIVE_DOSSIER": ""}
GRAPH = "https://graph.microsoft.com/v1.0/users/psa%40exemple.fr/drive/root"


@override_settings(**ONEDRIVE)
class OneDrive(SimpleTestCase):
    def test_lecteur_obligatoire(self):
        with override_settings(ONEDRIVE_UTILISATEUR=""), mock.patch.dict(os.environ, {"ONEDRIVE_UTILISATEUR": ""}):
            self.assertEqual(fichiers.variables_manquantes(fichiers.fournisseur()),
                             ["ONEDRIVE_UTILISATEUR ou ONEDRIVE_LECTEUR"])

    def test_envoi_cree_les_dossiers_manquants(self):
        existants = {"CLIENTS"}

        def element(req):
            chemin = req.full_url.split("root:/")[1].rstrip(":")
            if chemin.replace("%20", " ") not in existants:
                raise HTTPError(req.full_url, 404, "absent", {}, BytesIO(b"{}"))
            return {"id": "x", "folder": {}}
        s = FauxServeur([("POST", "login.microsoftonline.com", {"access_token": "a"}),
                         ("PUT", ":/content", {"id": "f"}), ("POST", ":/children", {"id": "d"}),
                         ("GET", "root:/", element)])
        with patcher(s):
            OneDriveStorage().save("CLIENTS/CU2701-0001/Espace client/a.pdf", ContentFile(b"x"))
        crees = [u for m, u in s.methodes() if m == "POST" and "children" in u]
        self.assertEqual(crees, [GRAPH + ":/CLIENTS:/children", GRAPH + ":/CLIENTS/CU2701-0001:/children"])
        self.assertEqual(s.methodes()[-1], ("PUT", GRAPH + ":/CLIENTS/CU2701-0001/Espace%20client/a.pdf:/content"))

    def test_gros_fichier_par_session(self):
        s = FauxServeur([("POST", "login.microsoftonline.com", {"access_token": "a"}),
                         ("GET", "gros.zip", (404, "{}")), ("GET", "root:/", {"id": "x", "folder": {}}),
                         ("POST", "createUploadSession", {"uploadUrl": "https://envoi.exemple/s"}),
                         ("PUT", "envoi.exemple", {})])
        with patcher(s):
            OneDriveStorage().save("CLIENTS/gros.zip", ContentFile(b"0" * (7 * 1024 * 1024)))
        morceaux = [t for m, u, t, _ in s.appels if "envoi.exemple" in u]
        self.assertEqual(len(morceaux), 2)
        self.assertNotIn("Authorization", morceaux[0])
        self.assertEqual(morceaux[1]["Content-range"], f"bytes 6553600-{7 * 1024 * 1024 - 1}/{7 * 1024 * 1024}")

    def test_lecteur_sharepoint(self):
        with override_settings(ONEDRIVE_LECTEUR="b!abc"):
            self.assertEqual(OneDriveStorage()._element("a.pdf"),
                             "https://graph.microsoft.com/v1.0/drives/b%21abc/root:/a.pdf:")


GOOGLE = {"SERVEUR_FICHIERS": "google_drive", "GOOGLE_DRIVE_ID": "0AXYZ", "GOOGLE_DRIVE_DOSSIER": "",
          "GOOGLE_DRIVE_CLE_JSON": "{}"}


@override_settings(**GOOGLE)
class GoogleDrive(SimpleTestCase):
    def setUp(self):
        patch = mock.patch.object(GoogleDriveStorage, "_renouveler", return_value=("a", 3600))
        patch.start()
        self.addCleanup(patch.stop)

    def arborescence(self, elements):
        """elements : {(id du parent, nom): {"id", "mimeType"}}."""
        def liste(req):
            from urllib.parse import parse_qs, urlsplit
            q = parse_qs(urlsplit(req.full_url).query)["q"][0]
            parent = q.split("'")[1]
            nom = q.split("name = '")[1].split("' and")[0]
            trouve = elements.get((parent, nom))
            return {"files": [trouve] if trouve else []}
        return liste

    def test_descend_par_les_noms_et_garde_les_dossiers(self):
        dossier = "application/vnd.google-apps.folder"
        elements = {("0AXYZ", "CLIENTS"): {"id": "c1", "mimeType": dossier},
                    ("c1", "CU2701-0001"): {"id": "c2", "mimeType": dossier},
                    ("c2", "a.pdf"): {"id": "f1", "mimeType": "application/pdf", "size": "5"}}
        s = FauxServeur([("GET", "/drive/v3/files?", self.arborescence(elements))])
        with patcher(s):
            g = GoogleDriveStorage()
            self.assertEqual(g.size("CLIENTS/CU2701-0001/a.pdf"), 5)
            self.assertTrue(g.dossier_existe("CLIENTS/CU2701-0001"))
            self.assertFalse(g.exists("CLIENTS/CU2701-0001/b.pdf"))
        # 3 recherches pour le premier chemin, puis une seule (dossiers gardés en mémoire)
        self.assertEqual(len(s.appels), 3 + 1 + 1)

    def test_envoi_nouveau_fichier(self):
        dossier = "application/vnd.google-apps.folder"
        elements = {("0AXYZ", "CLIENTS"): {"id": "c1", "mimeType": dossier}}
        s = FauxServeur([("GET", "/drive/v3/files?", self.arborescence(elements)),
                         ("POST", "upload/drive/v3/files", {"id": "f"})])
        with patcher(s):
            GoogleDriveStorage().save("CLIENTS/l'été.pdf", ContentFile(b"%PDF"))
        _, url, tetes, corps = s.appels[-1]
        self.assertIn("uploadType=multipart", url)
        self.assertIn(b'"parents": ["c1"]', corps)
        self.assertIn(b"%PDF", corps)


class FauxSMB:
    def __init__(self, racine):
        self.racine, self.sessions = racine, []

    def _p(self, unc):
        return os.path.join(self.racine, *unc.split("\\")[4:])

    def register_session(self, serveur, **kw):
        self.sessions.append((serveur, kw))

    def open_file(self, unc, mode):
        return open(self._p(unc), mode)

    def stat(self, unc):
        return os.stat(self._p(unc))

    def makedirs(self, unc, exist_ok):
        os.makedirs(self._p(unc), exist_ok=exist_ok)

    def rename(self, a, b):
        os.rename(self._p(a), self._p(b))

    def remove(self, unc):
        os.remove(self._p(unc))

    def rmdir(self, unc):
        os.rmdir(self._p(unc))

    def listdir(self, unc):
        return os.listdir(self._p(unc))


SMB = {"SERVEUR_FICHIERS": "smb", "SMB_SERVEUR": "nas.local", "SMB_PARTAGE": "Societe", "SMB_UTILISATEUR": "psa",
       "SMB_MOT_DE_PASSE": "x", "SMB_DOSSIER": "Commun", "SMB_PORT": 445, "SMB_CHIFFREMENT": True}


@override_settings(**SMB)
class PartageSMB(SimpleTestCase):
    def test_cycle_complet(self):
        with tempfile.TemporaryDirectory() as racine:
            faux = FauxSMB(racine)
            with mock.patch.object(SMBStorage, "smbclient", property(lambda self: faux)):
                s = fichiers.stockage()
                self.assertIsInstance(s, SMBStorage)
                self.assertEqual(s.unc("Commun/CLIENTS"), "\\\\nas.local\\Societe\\Commun\\CLIENTS")
                s.save("CLIENTS/DUVAL/a.txt", ContentFile(b"abc"))
                self.assertTrue(os.path.isfile(os.path.join(racine, "Commun", "CLIENTS", "DUVAL", "a.txt")))
                self.assertEqual(s.size("CLIENTS/DUVAL/a.txt"), 3)
                s.deplacer("CLIENTS/DUVAL", "CLIENTS/CU2701-0001")
                self.assertEqual(s.open("CLIENTS/CU2701-0001/a.txt").read(), b"abc")
                s.delete("CLIENTS/CU2701-0001/a.txt")
                s.delete("CLIENTS/CU2701-0001/a.txt")
                self.assertFalse(s.exists("CLIENTS/CU2701-0001/a.txt"))
                self.assertIn("Connecté au partage", s.tester())

    def test_session_chiffree_par_defaut(self):
        import smbclient
        with mock.patch.object(smbclient, "register_session") as session:
            SMBStorage().smbclient
        self.assertTrue(session.call_args.kwargs["encrypt"])
        self.assertEqual(session.call_args.args, ("nas.local",))
