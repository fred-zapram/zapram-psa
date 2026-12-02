import tempfile
from io import StringIO
from pathlib import Path

from django.core.management import call_command
from django.db import connection
from django.db.migrations.executor import MigrationExecutor
from django.test import TestCase, TransactionTestCase, override_settings

from clients.models import Client
from support import services
from support.models import Message, PieceJointe


class MigrationCodeClientTests(TransactionTestCase):
    avant = [("clients", "0002_grille_deplacements")]
    apres = [("clients", "0003_code_client")]

    def tearDown(self):
        executor = MigrationExecutor(connection)
        executor.loader.build_graph()
        executor.migrate(executor.loader.graph.leaf_nodes())

    def test_clients_existants_numerotes_par_ordre_de_creation(self):
        executor = MigrationExecutor(connection)
        executor.migrate(self.avant)
        Ancien = executor.loader.project_state(self.avant).apps.get_model("clients", "Client")
        a = Ancien.objects.create(nom="Élevage Allabouvette", code="EA",
                                  dossier_nextcloud="EXEMPLE/CLIENTS/ÉLEVAGE ALLABOUVETTE/")
        b = Ancien.objects.create(nom="Durand Marie", type="part", code="DM",
                                  dossier_nextcloud="EXEMPLE/CLIENTS/Mon dossier perso/")
        Ancien.objects.filter(pk=a.pk).update(cree_le="2027-01-15T10:00:00Z")
        Ancien.objects.filter(pk=b.pk).update(cree_le="2027-02-02T10:00:00Z")

        executor = MigrationExecutor(connection)
        executor.loader.build_graph()
        executor.migrate(self.apres)
        Nouveau = executor.loader.project_state(self.apres).apps.get_model("clients", "Client")
        a, b = Nouveau.objects.get(pk=a.pk), Nouveau.objects.get(pk=b.pk)
        self.assertEqual(a.code_client, "CU2701-0001")
        self.assertEqual(a.dossier_nextcloud, "EXEMPLE/CLIENTS/CU2701-0001/")
        self.assertEqual(b.code_client, "CU2702-0002")
        # Un chemin saisi à la main n'est pas touché.
        self.assertEqual(b.dossier_nextcloud, "EXEMPLE/CLIENTS/Mon dossier perso/")


class CommandeDossiersTests(TestCase):
    def setUp(self):
        self.media = tempfile.TemporaryDirectory()
        self.addCleanup(self.media.cleanup)
        self.racine = Path(self.media.name) / "EXEMPLE" / "CLIENTS"

    def lancer(self, *args):
        sortie = StringIO()
        with override_settings(MEDIA_ROOT=self.media.name, NEXTCLOUD_URL=""):
            call_command("dossiers_code_client", *args, stdout=sortie)
        return sortie.getvalue()

    def test_apercu_puis_deplacement(self):
        c = Client.objects.create(nom="Garage Rhône")
        ancien = self.racine / "GARAGE RHÔNE" / "Contrats"
        ancien.mkdir(parents=True)
        (ancien / "contrat.pdf").write_bytes(b"%PDF")

        sortie = self.lancer()
        self.assertIn(f"→ « EXEMPLE/CLIENTS/{c.code_client} »", sortie)
        self.assertTrue(ancien.exists())

        t = services.creer_ticket(sujet="Imprimante", client=c, notifier=False)
        m = Message.objects.create(ticket=t, type=Message.Type.CLIENT, texte="Photo")
        pj = PieceJointe.objects.create(
            message=m, nom="photo.png",
            fichier=f"EXEMPLE/CLIENTS/GARAGE RHÔNE/Espace client/Support/{t.reference}/photo.png")

        self.lancer("--appliquer")
        self.assertFalse((self.racine / "GARAGE RHÔNE").exists())
        self.assertTrue((self.racine / c.code_client / "Contrats" / "contrat.pdf").exists())
        pj.refresh_from_db()
        self.assertEqual(pj.fichier.name,
                         f"EXEMPLE/CLIENTS/{c.code_client}/Espace client/Support/{t.reference}/photo.png")

    def test_conflit_non_ecrase(self):
        c = Client.objects.create(nom="Garage Rhône")
        (self.racine / "GARAGE RHÔNE").mkdir(parents=True)
        (self.racine / c.code_client).mkdir()
        self.assertIn("à fusionner à la main", self.lancer("--appliquer"))
        self.assertTrue((self.racine / "GARAGE RHÔNE").exists())
