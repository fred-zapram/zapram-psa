"""Note privée du ticket : une seule par ticket, historique, insertions depuis la réponse, reprise des notes."""
from django.contrib.auth.models import User
from django.core.files.uploadedfile import SimpleUploadedFile
from django.db import connection
from django.db.migrations.executor import MigrationExecutor
from django.test import TestCase, TransactionTestCase, override_settings
from django.utils import timezone, translation

from droits.models import GroupeAuthentik
from support import services
from support.models import Message, NotePrivee, Ticket

from .outils import donnees


@override_settings(EMAIL_BACKEND="django.core.mail.backends.locmem.EmailBackend")
class NotePriveeTests(TestCase):
    def setUp(self):
        self.camille, self.pro, self.part, self.sophie, self.paul = donnees()
        self.lea = User.objects.create_user("lea", first_name="Léa", last_name="Morel", is_staff=True)
        GroupeAuthentik.objects.get(nom="IT").membres.add(self.lea)
        self.t = services.creer_ticket(sujet="Imprimante hors ligne", client=self.pro, demandeur=self.sophie,
                                       assigne=self.lea, notifier=False)
        self.client.force_login(self.lea)
        self.url = f"/support/{self.t.numero}/note-privee/"

    def test_panneau_affiche_sur_la_fiche_avec_les_insertions_rapides(self):
        r = self.client.get(f"/support/{self.t.numero}/")
        self.assertContains(r, 'id="note-privee"')
        self.assertContains(r, f"SAD avec {self.sophie}")
        self.assertContains(r, f"Appel avec {self.sophie}")
        self.assertContains(r, 'data-signature="Léa Morel"')
        self.assertContains(r, "Jamais visible du client")

    def test_une_seule_note_par_ticket_et_chaque_enregistrement_garde_une_version(self):
        self.client.post(self.url, {"texte": "Imprimante HP au 2e étage.", "version": 0})
        v1 = NotePrivee.objects.get(ticket=self.t).versions.first().pk
        self.client.force_login(self.camille)
        self.client.post(self.url, {"texte": "Imprimante HP au 2e étage.\nPilote réinstallé.", "version": v1})
        self.assertEqual(NotePrivee.objects.filter(ticket=self.t).count(), 1)
        note = NotePrivee.objects.get(ticket=self.t)
        self.assertEqual(note.texte, "Imprimante HP au 2e étage.\nPilote réinstallé.")
        self.assertEqual(note.modifie_par, self.camille)
        self.assertEqual([v.auteur for v in note.versions.all()], [self.camille, self.lea])
        r = self.client.get(f"/support/{self.t.numero}/")
        self.assertContains(r, "Historique (2 versions)")

    def test_un_enregistrement_sans_changement_ne_cree_pas_de_version(self):
        self.client.post(self.url, {"texte": "RAS", "version": 0})
        v = NotePrivee.objects.get(ticket=self.t).versions.first().pk
        self.client.post(self.url, {"texte": "RAS\r\n", "version": v})
        self.assertEqual(NotePrivee.objects.get(ticket=self.t).versions.count(), 1)

    def test_pas_d_ecrasement_si_un_collegue_a_enregistre_entre_temps(self):
        self.client.post(self.url, {"texte": "Version de Léa", "version": 0})
        self.client.force_login(self.camille)
        r = self.client.post(self.url, {"texte": "Version de Camille, écrite sur la page vide", "version": 0},
                             HTTP_ACCEPT="application/json")
        self.assertEqual(r.status_code, 409)
        self.assertIn("Léa Morel", r.json()["erreur"])
        self.assertEqual(NotePrivee.objects.get(ticket=self.t).texte, "Version de Léa")

    def test_reponse_json_pour_le_panneau(self):
        r = self.client.post(self.url, {"texte": "Mot de passe Wi-Fi dans 1Password", "version": 0},
                             HTTP_ACCEPT="application/json")
        self.assertEqual(r.status_code, 200)
        self.assertEqual(r.json()["version"], NotePrivee.objects.get(ticket=self.t).versions.first().pk)

    def test_reserve_a_l_equipe(self):
        self.client.logout()
        r = self.client.post(self.url, {"texte": "Intrus", "version": 0})
        self.assertEqual(r.status_code, 302)
        self.assertFalse(NotePrivee.objects.exists())

    def test_la_note_de_la_zone_de_reponse_s_ajoute_a_la_note_privee_datee_et_signee(self):
        services.enregistrer_note_privee(self.t, "Synthèse : imprimante réseau.", self.lea)
        quand = timezone.make_aware(timezone.datetime(2026, 12, 4, 14, 5))
        with translation.override("fr"):
            services.repondre(self.t, texte="Pilote mis à jour à distance.", auteur=self.camille, interne=True,
                              temps_min=20, maintenant=quand)
        note = NotePrivee.objects.get(ticket=self.t)
        self.assertEqual(note.texte, "Synthèse : imprimante réseau.\n\n"
                                     f"▸ 04/12/2026 14:05 · {self.camille.get_full_name() or self.camille.username}\n"
                                     "Pilote mis à jour à distance.")
        # Rien dans le fil : la note privée reste unique. Le temps est bien compté.
        self.assertFalse(self.t.messages.filter(type=Message.Type.NOTE, texte__contains="Pilote").exists())
        self.assertEqual(self.t.saisies_temps.get().duree_reelle_min, 20)

    def test_depuis_l_ecran_la_note_ne_part_pas_au_client(self):
        r = self.client.post(f"/support/{self.t.numero}/", {"texte": "Client injoignable", "interne": "1",
                                                            "statut": "", "mode": "distance"})
        self.assertEqual(r.status_code, 302)
        self.assertIn("Client injoignable", NotePrivee.objects.get(ticket=self.t).texte)
        self.assertFalse(self.t.messages.filter(type=Message.Type.REPONSE).exists())
        self.t.refresh_from_db()
        self.assertIsNone(self.t.premiere_reponse_le)

    def test_les_fichiers_d_une_note_restent_dans_le_fil(self):
        fichier = SimpleUploadedFile("capture.png", b"\x89PNG", content_type="image/png")
        services.repondre(self.t, texte="Voir la capture", auteur=self.lea, interne=True, fichiers=[fichier])
        m = self.t.messages.get(type=Message.Type.NOTE, pieces_jointes__isnull=False)
        self.assertEqual(m.pieces_jointes.get().nom, "capture.png")
        self.assertIn("Voir la capture", NotePrivee.objects.get(ticket=self.t).texte)


class RepriseDesNotesInternesTests(TransactionTestCase):
    """Migration 0010 : les notes internes déjà écrites forment la note privée, sans rien effacer du fil."""
    avant = [("support", "0009_note_privee")]
    apres = [("support", "0010_reprise_notes_internes")]

    def test_reprise(self):
        executor = MigrationExecutor(connection)
        executor.migrate(self.avant)
        apps = executor.loader.project_state(self.avant).apps
        Ticket_ = apps.get_model("support", "Ticket")
        Message_ = apps.get_model("support", "Message")
        User_ = apps.get_model("auth", "User")
        lea = User_.objects.create(username="lea", first_name="Léa", last_name="Morel")
        t = Ticket_.objects.create(numero=1, sujet="Messagerie", canal="telephone")
        autre = Ticket_.objects.create(numero=2, sujet="Sans note", canal="mail")
        base = timezone.make_aware(timezone.datetime(2026, 3, 2, 9, 0))
        Message_.objects.create(ticket=t, type="note", texte="Description saisie au téléphone", cree_le=base)
        Message_.objects.create(ticket=t, type="note", texte="Boîte pleine, archivage lancé.", auteur=lea,
                                cree_le=base + timezone.timedelta(hours=1))
        Message_.objects.create(ticket=t, type="reponse", texte="C'est réglé.", auteur=lea,
                                cree_le=base + timezone.timedelta(hours=2))
        Message_.objects.create(ticket=t, type="note", texte="Rappeler vendredi.", auteur=lea,
                                cree_le=base + timezone.timedelta(hours=3))
        Message_.objects.create(ticket=autre, type="client", texte="Bonjour", cree_le=base)

        executor = MigrationExecutor(connection)
        executor.loader.build_graph()
        executor.migrate(self.apres)
        apps = executor.loader.project_state(self.apres).apps
        Note = apps.get_model("support", "NotePrivee")
        note = Note.objects.get(ticket_id=t.pk)
        self.assertEqual(note.texte, "▸ 02/03/2026 10:00 · Léa Morel\nBoîte pleine, archivage lancé.\n\n"
                                     "▸ 02/03/2026 12:00 · Léa Morel\nRappeler vendredi.")
        self.assertEqual(note.versions.count(), 1)
        self.assertFalse(Note.objects.filter(ticket_id=autre.pk).exists())
        self.assertEqual(apps.get_model("support", "Message").objects.filter(ticket_id=t.pk).count(), 4)
