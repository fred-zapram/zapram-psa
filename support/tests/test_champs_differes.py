from django.db.models import ProtectedError
from django.test import TestCase

from clients.models import Client
from support.models import Ticket


class TicketChampsDifferesTests(TestCase):
    def setUp(self):
        self.client_fiche = Client.objects.create(nom="Client test", statut="client")
        self.ticket = Ticket.objects.create(client=self.client_fiche, sujet="Essai")

    def test_chargement_partiel_sans_recursion(self):
        t = Ticket.objects.only("pk").get(pk=self.ticket.pk)
        self.assertIsNone(t._statut_initial)
        self.assertEqual(t.statut, self.ticket.statut)

    def test_suppression_du_client_bloquee_proprement(self):
        with self.assertRaises(ProtectedError):
            self.client_fiche.delete()
