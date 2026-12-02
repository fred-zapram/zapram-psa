"""Compilation de la documentation sur le serveur, avec les secrets lus dans 1Password Connect."""
import io
import shutil
import unittest
from unittest import mock

import pikepdf
from django.contrib.auth.models import User
from django.test import TestCase, override_settings

from annexes import latex
from clients.models import Client
from documentation import compilation, generation, onepassword
from documentation.models import AccesSecret, Documentation
from droits.models import GroupeAuthentik

SECRET = "S3cr_et&50%"


@override_settings(ONEPASSWORD_CONNECT_URL="http://connect.test", ONEPASSWORD_CONNECT_JETON="jeton")
class CompilationTests(TestCase):
    def setUp(self):
        self.camille = User.objects.create_user("camille", password="x", is_staff=True)
        GroupeAuthentik.objects.get_or_create(nom="IT")[0].membres.add(self.camille)
        self.client.force_login(self.camille)
        self.ferme = Client.objects.create(nom="Ferme des Trois Chênes", statut="client")
        self.doc = Documentation.pour(self.ferme)
        self.doc.sections.filter(cle="serveurs").update(contenu="NAS : {{secret:nas_admin}} {{secret:absent}}")
        self.elements = [{"id": "i1", "title": "nas_admin"},
                         {"id": "i2", "title": f"dmg_{self.doc.volume}"}]

    def faux_api(self, chemin):
        if chemin.startswith("/v1/vaults?filter="):
            return [{"id": "v1"}]
        if chemin == "/v1/vaults/v1/items":
            return self.elements
        if chemin == "/v1/vaults/v1/items/i1":
            return {"fields": [{"purpose": "PASSWORD", "value": SECRET}]}
        if chemin == "/v1/vaults/v1/items/i2":
            return {"fields": [{"purpose": "PASSWORD", "value": "mdp-client"}]}
        raise AssertionError(chemin)

    def test_tex_serveur_change_la_racine(self):
        tex = generation.tex(self.doc, racine_secrets="secrets")
        self.assertLess(tex.index(r"\def\zapramsecretsroot{secrets}"), tex.index(r"\documentclass"))
        self.assertNotIn("zapramsecretsroot", generation.tex(self.doc))  # le .tex du Mac ne change pas

    def test_secrets_ecrits_dans_le_dossier_temporaire(self):
        capture = {}

        def faux_compiler(source, fichiers=(), nom="", **_):
            capture.update(source=source, fichiers=list(fichiers))
            return b"%PDF-1.4 faux"
        with mock.patch.object(onepassword, "_api", side_effect=self.faux_api), \
                mock.patch.object(latex, "compiler", side_effect=faux_compiler):
            octets, manquants = compilation.pdf(self.doc)
        self.assertEqual(manquants, ["absent"])
        self.assertEqual(capture["fichiers"], [(f"secrets/{self.doc.volume}/nas_admin.txt", rb"S3cr\_et\&50\%")])
        self.assertNotIn(SECRET, capture["source"])

    def test_journal_de_compilation_caviarde(self):
        erreur = latex.ErreurCompilation("La compilation LaTeX a échoué.", "! Erreur près de S3cr\\_et\\&50\\%")
        with mock.patch.object(onepassword, "_api", side_effect=self.faux_api), \
                mock.patch.object(latex, "compiler", side_effect=erreur), \
                mock.patch.object(latex, "compilateur", return_value="/usr/bin/xelatex"):
            r = self.client.post(f"/documentation/{self.ferme.pk}/pdf/", {"copie": "interne"}, follow=True)
        self.assertNotContains(r, "S3cr")
        self.assertContains(r, "REDACTED")
        self.assertEqual(AccesSecret.objects.get().action, "echec")

    def test_sans_connect_bouton_indisponible(self):
        with override_settings(ONEPASSWORD_CONNECT_URL=""):
            r = self.client.get(f"/documentation/{self.ferme.pk}/generer/")
            self.assertContains(r, "pas encore configuré")
            r = self.client.post(f"/documentation/{self.ferme.pk}/pdf/", {"copie": "interne"})
        self.assertEqual(r.status_code, 302)
        self.assertFalse(AccesSecret.objects.exists())

    def test_copie_client_sans_mot_de_passe(self):
        self.elements = self.elements[:1]
        with mock.patch.object(onepassword, "_api", side_effect=self.faux_api), \
                mock.patch.object(latex, "compilateur", return_value="/usr/bin/xelatex"), \
                mock.patch.object(latex, "compiler") as compiler:
            r = self.client.post(f"/documentation/{self.ferme.pk}/pdf/", {"copie": "client"}, follow=True)
        compiler.assert_not_called()
        self.assertContains(r, f"pdf_{self.doc.volume}")

    def test_lecture_get_refusee(self):
        self.assertEqual(self.client.get(f"/documentation/{self.ferme.pk}/pdf/").status_code, 405)

    def test_chiffrement_aes256(self):
        sortie = io.BytesIO()
        with pikepdf.new() as p:
            p.add_blank_page()
            p.save(sortie)
        chiffre = compilation.chiffrer(sortie.getvalue(), "mdp-client")
        with self.assertRaises(pikepdf.PasswordError):
            pikepdf.open(io.BytesIO(chiffre))
        with pikepdf.open(io.BytesIO(chiffre), password="mdp-client") as p:
            self.assertTrue(p.is_encrypted)
            self.assertEqual(p.encryption.R, 6)
            self.assertEqual(len(p.pages), 1)

    @unittest.skipUnless(shutil.which("xelatex"), "XeLaTeX absent")
    def test_compilation_reelle(self):
        with mock.patch.object(onepassword, "_api", side_effect=self.faux_api):
            r = self.client.post(f"/documentation/{self.ferme.pk}/pdf/", {"copie": "interne", "garder_vides": "1"})
            self.assertEqual(r.status_code, 200, r.content[:2000])
            self.assertEqual(r["Cache-Control"], "no-store")
            self.assertIn("INTERNE", r["Content-Disposition"])
            texte = _texte(r.content)
            self.assertIn(SECRET, texte)
            self.assertIn("REDACTED", texte)  # « absent » n'est pas dans le coffre
            r = self.client.post(f"/documentation/{self.ferme.pk}/pdf/", {"copie": "client"})
        self.assertEqual(r.status_code, 200)
        with self.assertRaises(pikepdf.PasswordError):
            pikepdf.open(io.BytesIO(r.content))
        self.assertIn(SECRET, _texte(r.content, "mdp-client"))
        self.assertEqual([a.action for a in AccesSecret.objects.order_by("date")], ["pdf", "pdf_client"])


def _texte(octets, mot_de_passe=""):
    """Texte du PDF (pdftotext s'il est là, sinon les flux bruts décompressés)."""
    import subprocess
    import tempfile
    if shutil.which("pdftotext"):
        with tempfile.NamedTemporaryFile(suffix=".pdf") as f:
            f.write(octets)
            f.flush()
            return subprocess.run(["pdftotext", "-upw", mot_de_passe, f.name, "-"], capture_output=True,
                                  check=True).stdout.decode()
    raise unittest.SkipTest("pdftotext absent")
