"""Connecteur Slack : API simulée (aucun appel réseau)."""
import os
from unittest import mock

from django.test import TestCase

from integrations.base import Connecteur, ErreurConnecteur
from integrations.execution import tester
from integrations.models import Integration
from integrations.registre import connecteur
from support import services
from support.models import Priorite, Ticket
from support.tests.outils import donnees


def faux_slack(appels, erreur=None):
    def requete(self, methode, url, **kw):
        appels.append((url.rsplit("/", 1)[-1], kw))
        if erreur:
            return {"ok": False, "error": erreur}
        if url.endswith("/auth.test"):
            return {"ok": True, "team": "Exemple", "user": "psa"}
        return {"ok": True, "channel": "C0123", "ts": "1.2"}
    return requete


@mock.patch.dict(os.environ, {"INTEGRATION_SLACK_JETON": "xoxb-test"})
class SlackTests(TestCase):
    def setUp(self):
        self.integration = Integration.objects.create(code="slack", active=True, reglages={"canal": "C0123"})
        self.camille, self.pro, self.part, self.sophie, self.paul = donnees()
        self.appels = []
        faux = mock.patch.object(Connecteur, "requete", faux_slack(self.appels))
        faux.start()
        self.addCleanup(faux.stop)

    def creer(self, **champs):
        with self.captureOnCommitCallbacks(execute=True):
            return services.creer_ticket(sujet="Plus d'Internet <au bureau>", client=self.pro, demandeur=self.sophie,
                                         description="Mot de passe : secret", notifier=False, **champs)

    def messages(self):
        return [kw["json_corps"] for methode, kw in self.appels if methode == "chat.postMessage"]

    def test_connexion(self):
        ok, message = tester(connecteur("slack"))
        self.assertTrue(ok, message)
        self.assertIn("Exemple", message)
        self.assertEqual(self.appels[0][1]["jeton"], "xoxb-test")

    def test_erreur_traduite(self):
        with mock.patch.object(Connecteur, "requete", faux_slack([], erreur="not_in_channel")):
            with self.assertRaises(ErreurConnecteur) as e:
                connecteur("slack").poster("test")
        self.assertIn("/invite", str(e.exception))

    def test_nouveau_ticket_du_portail(self):
        t = self.creer(canal=Ticket.Canal.PORTAIL)
        (m,) = self.messages()
        self.assertEqual(m["channel"], "C0123")
        self.assertIn("*Nouveau ticket*", m["text"])
        self.assertIn(f"/support/{t.numero}/|{t.reference}>", m["text"])
        self.assertIn("Plus d'Internet &lt;au bureau&gt; · Menuiserie Duval", m["text"])
        self.assertNotIn("secret", m["text"])  # jamais le texte de la demande

    def test_ticket_saisi_par_l_equipe_pas_annonce(self):
        self.creer(canal=Ticket.Canal.TELEPHONE)
        self.assertEqual(self.messages(), [])

    def test_panne_generale_et_urgent(self):
        self.creer(canal=Ticket.Canal.PORTAIL, etiquettes="panne-generale")
        self.creer(canal=Ticket.Canal.TELEPHONE, priorite=Priorite.URGENTE)
        textes = [m["text"] for m in self.messages()]
        self.assertIn("*Panne générale*", textes[0])
        self.assertIn("*Ticket urgent*", textes[1])

    def test_cases_decochees(self):
        self.integration.reglages = {"canal": "C0123", "nouveaux": False, "urgences": False, "escalades": False}
        self.integration.save()
        t = self.creer(canal=Ticket.Canal.PORTAIL, etiquettes="panne-generale")
        with self.captureOnCommitCallbacks(execute=True):
            services.escalader(t, vers=self.camille, motif="Serveur en panne")
        self.assertEqual(self.messages(), [])

    def test_escalade(self):
        t = self.creer(canal=Ticket.Canal.TELEPHONE)
        with self.captureOnCommitCallbacks(execute=True):
            services.escalader(t, vers=self.camille, motif="Serveur en panne")
        (m,) = self.messages()
        self.assertIn("*Escalade au niveau 2*", m["text"])
        self.assertIn("Pour camille : Serveur en panne", m["text"])

    def test_slack_en_panne_ne_bloque_pas_le_ticket(self):
        with mock.patch.object(Connecteur, "requete", side_effect=ErreurConnecteur("Slack ne répond pas.")):
            with self.assertLogs("integrations", level="ERROR"):
                t = self.creer(canal=Ticket.Canal.PORTAIL)
        self.assertTrue(Ticket.objects.filter(pk=t.pk).exists())

    def test_desactive(self):
        Integration.objects.update(active=False)
        self.creer(canal=Ticket.Canal.PORTAIL)
        self.assertEqual(self.appels, [])
