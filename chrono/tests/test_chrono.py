from datetime import timedelta

from django.contrib.auth.models import User
from django.db import IntegrityError, transaction
from django.test import TestCase
from django.utils import timezone

from chrono import cibles, services
from chrono.models import Chrono
from support import services as support
from support.models import Ticket
from support.tests.outils import donnees


class ChronoServicesTests(TestCase):
    def setUp(self):
        self.camille, self.pro, self.part, self.sophie, self.paul = donnees()
        self.t1 = support.creer_ticket(sujet="Imprimante", client=self.part, notifier=False)
        self.t2 = support.creer_ticket(sujet="Wi-Fi", client=self.pro, notifier=False)
        self.h0 = timezone.now()

    def test_pause_reprise_et_cumul(self):
        c = services.demarrer(self.camille, self.t1, self.h0)
        services.pause(c, self.h0 + timedelta(minutes=10))
        self.assertEqual(c.secondes(self.h0 + timedelta(hours=2)), 600)  # en pause : n'avance plus
        services.reprendre(c, self.h0 + timedelta(minutes=30))
        c.refresh_from_db()
        self.assertEqual(c.secondes(self.h0 + timedelta(minutes=35, seconds=20)), 920)
        self.assertEqual(c.minutes(self.h0 + timedelta(minutes=35, seconds=20)), 15)
        self.assertEqual(c.duree_texte(self.h0 + timedelta(hours=1, minutes=25, seconds=5)), "1:05:05")

    def test_un_seul_chrono_en_marche(self):
        c1 = services.demarrer(self.camille, self.t1, self.h0)
        c2 = services.demarrer(self.camille, self.t2, self.h0 + timedelta(minutes=5))
        c1.refresh_from_db()
        self.assertFalse(c1.en_marche)
        self.assertEqual(c1.cumul_s, 300)
        self.assertTrue(c2.en_marche)
        # Relancer le même objet ne crée pas de second chrono.
        services.demarrer(self.camille, self.t2, self.h0 + timedelta(minutes=6))
        self.assertEqual(Chrono.objects.count(), 2)
        with self.assertRaises(IntegrityError), transaction.atomic():
            Chrono.objects.filter(pk=c1.pk).update(reprise_le=self.h0)
        # Une autre personne a ses propres chronos.
        jp = User.objects.create_user("jp", is_staff=True)
        services.demarrer(jp, self.t1, self.h0)
        self.assertEqual(Chrono.objects.filter(reprise_le__isnull=False).count(), 2)

    def test_arret_cree_la_saisie_du_ticket(self):
        c = services.demarrer(self.camille, self.t1, self.h0)
        saisie = services.arreter(c, {"mode": "distance", "description": "Pilote", "facturable": True},
                                  maintenant=self.h0 + timedelta(minutes=17))
        self.assertEqual((saisie.duree_reelle_min, saisie.duree_facturee_min), (17, 30))
        self.assertEqual(saisie.intervenant, self.camille)
        self.assertFalse(Chrono.objects.exists())
        c = services.demarrer(self.camille, self.t1, self.h0)
        saisie = services.arreter(c, {"mode": "sur_place"}, maintenant=self.h0 + timedelta(minutes=20))
        self.assertEqual(saisie.duree_facturee_min, 60)

    def test_invitation_seulement_tickets_de_service_ouverts(self):
        cible = cibles.pour(Ticket)
        self.assertTrue(cible.invitation(self.t1))
        self.t1.type = Ticket.Type.QUESTION
        self.assertFalse(cible.invitation(self.t1))
        self.t2.statut = Ticket.Statut.FERME
        self.assertFalse(cible.invitation(self.t2))
        self.assertEqual(cibles.depuis_cle(cibles.cle_objet(self.t1)), self.t1)
        self.assertIsNone(cibles.depuis_cle("auth.user:1"))


class ChronoEcransTests(TestCase):
    def setUp(self):
        self.camille, self.pro, self.part, self.sophie, self.paul = donnees()
        self.client.force_login(self.camille)
        self.t = support.creer_ticket(sujet="Imprimante", client=self.part, notifier=False)
        self.url = f"/support/{self.t.numero}/"

    def test_invitation_puis_boutons(self):
        r = self.client.get(self.url)
        self.assertContains(r, "Vous travaillez sur ce ticket ?")
        r = self.client.post("/chrono/demarrer/", {"cible": f"support.ticket:{self.t.pk}", "suivant": self.url})
        self.assertRedirects(r, self.url)
        c = Chrono.objects.get()
        r = self.client.get(self.url)
        self.assertContains(r, "chrono-pastille--marche")
        self.assertContains(r, "ASK-0001 · Imprimante")
        self.assertContains(r, "Arrêter le chrono et compter")
        self.assertContains(r, "bouton--vif")  # Pause en couleur vive tant que le chrono tourne
        self.assertNotContains(r, "Vous travaillez sur ce ticket ?")
        self.client.post(f"/chrono/{c.pk}/pause/", {"suivant": self.url})
        c.refresh_from_db()
        self.assertFalse(c.en_marche)
        self.client.post(f"/chrono/{c.pk}/reprendre/", {"suivant": self.url})
        r = self.client.post(f"/chrono/{c.pk}/arreter/", {"minutes": "50", "mode": "distance", "facturable": "on",
                                                          "description": "Réinstallé", "suivant": self.url})
        self.assertRedirects(r, self.url)
        s = self.t.saisies_temps.get()
        self.assertEqual((s.duree_reelle_min, s.duree_facturee_min, s.description), (50, 60, "Réinstallé"))
        self.assertFalse(Chrono.objects.exists())

    def test_reponse_emporte_le_chrono(self):
        c = services.demarrer(self.camille, self.t, timezone.now() - timedelta(minutes=8))
        self.client.post(self.url, {"texte": "C'est réglé", "statut": "resolu", "mode": "distance", "chrono": "1"})
        s = self.t.saisies_temps.get()
        self.assertEqual((s.duree_reelle_min, s.duree_facturee_min), (8, 15))
        self.assertFalse(Chrono.objects.filter(pk=c.pk).exists())

    def test_reponse_et_note_laissent_tourner_le_chrono(self):
        c = services.demarrer(self.camille, self.t, timezone.now() - timedelta(minutes=8))
        self.client.post(self.url, {"texte": "Je regarde", "statut": "", "mode": "distance"})
        self.client.post(self.url, {"texte": "Piste : pilote", "interne": "on", "statut": "", "mode": "distance"})
        c.refresh_from_db()
        self.assertTrue(c.en_marche)
        self.assertFalse(self.t.saisies_temps.exists())
        # La note va dans la note privée unique du ticket, pas dans le fil.
        self.assertIn("Piste : pilote", self.t.note_privee.texte)

    def test_resolu_sans_message_arrete_le_chrono(self):
        c = services.demarrer(self.camille, self.t, timezone.now() - timedelta(minutes=20))
        r = self.client.post(self.url, {"texte": "", "statut": "resolu", "mode": "distance"})
        self.assertRedirects(r, self.url)
        self.assertFalse(Chrono.objects.filter(pk=c.pk).exists())
        self.assertEqual(self.t.saisies_temps.get().duree_facturee_min, 30)
        self.t.refresh_from_db()
        self.assertEqual(self.t.statut, "resolu")
        self.assertFalse(self.t.messages.filter(texte="").exclude(type="systeme").exists())

    def test_resolu_par_les_proprietes_arrete_le_chrono(self):
        c = services.demarrer(self.camille, self.t, timezone.now() - timedelta(minutes=10))
        self.client.post(self.url + "proprietes/", {"statut": "resolu", "priorite": self.t.priorite,
                                                     "type": self.t.type, "facturable": "on"})
        self.assertFalse(Chrono.objects.filter(pk=c.pk).exists())
        self.assertEqual(self.t.saisies_temps.get().duree_facturee_min, 15)

    def test_reponse_vide_refusee(self):
        c = services.demarrer(self.camille, self.t)
        r = self.client.post(self.url, {"texte": "  ", "statut": "attente_client", "mode": "distance"})
        self.assertContains(r, "Écrivez un message")
        self.assertTrue(Chrono.objects.filter(pk=c.pk).exists())

    def test_quitter_le_ticket_met_le_chrono_en_pause(self):
        from support.models import Ticket
        c = services.demarrer(self.camille, self.t, timezone.now() - timedelta(minutes=5))
        self.client.get(self.url)  # la fiche elle-même
        self.client.get(self.url + "modifier/")  # une de ses sous-pages
        c.refresh_from_db()
        self.assertTrue(c.en_marche)
        autre = Ticket.objects.create(sujet="Autre souci", client=self.t.client)
        r = self.client.get(f"/support/{autre.numero}/")
        c.refresh_from_db()
        self.assertFalse(c.en_marche)
        self.assertGreaterEqual(c.cumul_s, 300)
        self.assertNotContains(r, "chrono-pastille--marche")
        self.assertContains(r, "Chrono en pause")

    def test_un_fichier_ou_un_appel_en_arriere_plan_ne_met_pas_en_pause(self):
        c = services.demarrer(self.camille, self.t)
        self.client.get("/support/", headers={"X-Requested-With": "fetch"})
        self.client.get("/reglages/importation/modele/clients.csv")
        self.client.get("/support/", headers={"Sec-Fetch-Dest": "image"})
        c.refresh_from_db()
        self.assertTrue(c.en_marche)

    def test_abandon_et_chrono_d_un_autre(self):
        jp = User.objects.create_user("jp", is_staff=True)
        autre = services.demarrer(jp, self.t)
        self.assertEqual(self.client.post(f"/chrono/{autre.pk}/pause/").status_code, 404)
        c = services.demarrer(self.camille, self.t)
        self.client.post(f"/chrono/{c.pk}/abandonner/")
        self.assertFalse(Chrono.objects.filter(pk=c.pk).exists())
        self.assertFalse(self.t.saisies_temps.exists())

    def test_module_ferme(self):
        jp = User.objects.create_user("jp", is_staff=True)  # pas dans le groupe IT
        self.client.force_login(jp)
        r = self.client.post("/chrono/demarrer/", {"cible": f"support.ticket:{self.t.pk}"})
        self.assertEqual(r.status_code, 403)
        self.assertFalse(Chrono.objects.exists())
