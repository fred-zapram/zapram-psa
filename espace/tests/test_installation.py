"""Installation hors Coolify : secrets lus dans des fichiers, tâches planifiées intégrées."""
import os
import tempfile
from io import StringIO
from pathlib import Path
from unittest import mock

from django.core.management import call_command
from django.core.management.base import CommandError
from django.test import TestCase

from config import settings as reglages
from espace.management.commands import psa_planificateur


class SecretsFichiersTests(TestCase):
    def test_variable_file_lue_sans_ecraser_une_valeur_existante(self):
        with tempfile.TemporaryDirectory() as d:
            f = Path(d) / "secret.txt"
            f.write_text("valeur-du-fichier\n")
            env = {"PSA_ESSAI_SECRET_FILE": str(f), "PSA_ESSAI_DEJA_FILE": str(f), "PSA_ESSAI_DEJA": "garde"}
            with mock.patch.dict(os.environ, env):
                reglages._lire_secrets_fichiers()
                self.assertEqual(os.environ["PSA_ESSAI_SECRET"], "valeur-du-fichier")
                self.assertEqual(os.environ["PSA_ESSAI_DEJA"], "garde")

    def test_fichier_absent_arrete_le_demarrage(self):
        with mock.patch.dict(os.environ, {"PSA_ESSAI_ABSENT_FILE": "/inexistant/secret.txt"}):
            with self.assertRaisesRegex(RuntimeError, "PSA_ESSAI_ABSENT_FILE"):
                reglages._lire_secrets_fichiers()


class PlanificateurTests(TestCase):
    def test_une_fois_lance_chaque_tache_et_survit_a_un_echec(self):
        appels = []

        def faux(nom, **kw):
            appels.append(nom)
            if nom == "support_automatismes":
                raise RuntimeError("panne")
            if nom == "integrations_synchroniser":
                raise CommandError("pas encore réglée")

        sortie, erreurs = StringIO(), StringIO()
        with mock.patch.object(psa_planificateur, "call_command", side_effect=faux), \
                mock.patch.dict(os.environ, {"PSA_TACHES_DESACTIVEES": "droits_synchroniser"}):
            call_command("psa_planificateur", "--une-fois", stdout=sortie, stderr=erreurs)
        self.assertEqual(appels, ["support_relever_mails", "integrations_synchroniser", "support_automatismes"])
        self.assertIn("support_automatismes : échec", erreurs.getvalue())
        self.assertIn("integrations_synchroniser : pas encore réglée", erreurs.getvalue())


class DossierSecretsTests(TestCase):
    def test_un_fichier_par_variable(self):
        with tempfile.TemporaryDirectory() as d:
            (Path(d) / "PSA_ESSAI_JETON.txt").write_text("jeton-du-dossier\n")
            (Path(d) / "PSA_ESSAI_SANS_EXTENSION").write_text("valeur")
            (Path(d) / "AUTRE_OUTIL.txt").write_text("ignoré")
            (Path(d) / "minuscules.txt").write_text("ignoré")
            with mock.patch.dict(os.environ, {"PSA_SECRETS_DOSSIER": d}):
                reglages._lire_secrets_fichiers()
                self.assertEqual(os.environ["PSA_ESSAI_JETON"], "jeton-du-dossier")
                self.assertEqual(os.environ["PSA_ESSAI_SANS_EXTENSION"], "valeur")
                self.assertNotIn("AUTRE_OUTIL", os.environ)
                self.assertNotIn("minuscules", os.environ)

    def test_identifiants_systemd(self):
        # ImportCredential=psa.* : systemd dépose « psa.NOM » dans $CREDENTIALS_DIRECTORY.
        with tempfile.TemporaryDirectory() as d:
            (Path(d) / "psa.PSA_ESSAI_SYSTEMD").write_text("valeur-dechiffree\n")
            (Path(d) / "autre.SERVICE").write_text("ignoré")
            with mock.patch.dict(os.environ, {"CREDENTIALS_DIRECTORY": d}):
                reglages._lire_secrets_fichiers()
                self.assertEqual(os.environ["PSA_ESSAI_SYSTEMD"], "valeur-dechiffree")
                self.assertNotIn("autre.SERVICE", os.environ)

    def test_dossier_absent_arrete_le_demarrage(self):
        with mock.patch.dict(os.environ, {"PSA_SECRETS_DOSSIER": "/inexistant"}):
            with self.assertRaisesRegex(RuntimeError, "PSA_SECRETS_DOSSIER"):
                reglages._lire_secrets_fichiers()
