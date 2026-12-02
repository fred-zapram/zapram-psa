"""Visio (Nextcloud Talk, Zoom) : bouton du ticket, bouton du rendez-vous, API simulées (aucun appel réseau)."""
import os
from datetime import timedelta
from unittest import mock

from django.core import mail
from django.core.cache import cache
from django.test import TestCase, override_settings
from django.utils import timezone

from commandes.models import BonCommande, RendezVous
from integrations.base import Connecteur, ErreurConnecteur
from integrations.execution import tester
from integrations.models import Integration
from integrations.registre import connecteur
from support import services
from support.tests.outils import donnees
from visio import outils
from visio.models import Visio

NEXTCLOUD = {"NEXTCLOUD_URL": "https://cloud.exemple.fr/", "NEXTCLOUD_UTILISATEUR": "zapram-psa",
             "NEXTCLOUD_MOT_DE_PASSE": "mdp-app", "NEXTCLOUD_AGENDA": "personal_shared_by_camille"}


def activer(code, **reglages):
    return Integration.objects.update_or_create(code=code, defaults={"active": True, "reglages": reglages})[0]


def fausse_api(appels, talk=True, droits="meeting:write:meeting:admin", refus=None):
    def requete(self, methode, url, **kw):
        appels.append((methode, url, kw))
        if refus and refus.pop():
            raise ErreurConnecteur("Zoom refuse l'accès (401) : clé ou droits à vérifier.")
        if url.endswith("/cloud/capabilities"):
            return {"ocs": {"data": {"capabilities": {"spreed": {}} if talk else {"files": {}}}}}
        if url.endswith("/apps/spreed/api/v4/room"):
            return {"ocs": {"data": {"token": "ab12cd34", "type": 3}}}
        if url == "https://zoom.us/oauth/token":
            return {"access_token": f"jeton-{len(appels)}", "expires_in": 3600, "scope": droits}
        if url.startswith("https://api.zoom.us/v2/users/"):
            return {"id": 85512345678, "join_url": "https://zoom.us/j/85512345678?pwd=abc", "start_url": "https://zoom.us/s/x"}
        raise AssertionError(url)
    return requete


class Base(TestCase):
    def setUp(self):
        cache.clear()
        self.camille, self.pro, self.part, self.sophie, self.paul = donnees()
        self.client.force_login(self.camille)
        self.t = services.creer_ticket(sujet="Outlook plante", client=self.pro, demandeur=self.sophie, notifier=False)
        self.appels = []
        faux = mock.patch.object(Connecteur, "requete", fausse_api(self.appels))
        faux.start()
        self.addCleanup(faux.stop)


@override_settings(**NEXTCLOUD)
class TalkTests(Base):
    def setUp(self):
        super().setUp()
        activer("talk")

    def test_connexion(self):
        ok, message = tester(connecteur("talk"))
        self.assertTrue(ok, message)
        self.assertIn("cloud.exemple.fr", message)
        self.assertEqual(self.appels[0][2]["auth_basique"], ("zapram-psa", "mdp-app"))

    def test_talk_absent(self):
        with mock.patch.object(Connecteur, "requete", fausse_api([], talk=False)):
            ok, message = tester(connecteur("talk"))
        self.assertFalse(ok)
        self.assertIn("Talk n'est pas installée", message)

    @override_settings(NEXTCLOUD_MOT_DE_PASSE="")
    def test_sans_compte_de_service(self):
        self.assertEqual(connecteur("talk").manquants(), ["Compte de service Nextcloud (variables NEXTCLOUD_*)"])

    def test_panneau(self):
        r = self.client.get(f"/support/{self.t.numero}/")
        self.assertContains(r, "Lancer une visio")
        self.assertContains(r, "Envoyer le lien à sophie@duval.fr")
        self.assertContains(r, 'name="envoyer" value="1" checked')

    def test_pas_de_panneau_si_desactive(self):
        Integration.objects.update(active=False)
        self.assertNotContains(self.client.get(f"/support/{self.t.numero}/"), "Lancer une visio")
        self.assertEqual(self.client.post(f"/support/visio/ticket/{self.t.numero}/").status_code, 404)

    def test_lancer_et_envoyer(self):
        with self.captureOnCommitCallbacks(execute=True):
            r = self.client.post(f"/support/visio/ticket/{self.t.numero}/", {"outil": "talk", "envoyer": "1"})
        self.assertRedirects(r, f"/support/{self.t.numero}/", fetch_redirect_response=False)
        methode, url, kw = self.appels[-1]
        self.assertEqual((methode, url), ("POST", "https://cloud.exemple.fr/ocs/v2.php/apps/spreed/api/v4/room"))
        self.assertEqual(kw["json_corps"]["roomType"], 3)
        self.assertIn(self.t.reference, kw["json_corps"]["roomName"])
        self.assertEqual(kw["entetes"], {"OCS-APIRequest": "true"})
        v = Visio.objects.get()
        self.assertEqual((v.outil, v.lien, v.ticket, v.cree_par), ("talk", "https://cloud.exemple.fr/call/ab12cd34", self.t, self.camille))
        self.assertTrue(v.envoyee_au_client)
        self.assertEqual(len(mail.outbox), 1)
        self.assertEqual(mail.outbox[0].to, ["sophie@duval.fr"])
        self.assertIn("https://cloud.exemple.fr/call/ab12cd34", mail.outbox[0].body)
        page = self.client.get(f"/support/{self.t.numero}/")
        self.assertContains(page, "Rejoindre la visio Nextcloud Talk")
        self.assertContains(page, "lien envoyé au client")
        self.assertContains(page, "Nouvelle visio")

    def test_lancer_sans_envoyer(self):
        with self.captureOnCommitCallbacks(execute=True):
            self.client.post(f"/support/visio/ticket/{self.t.numero}/", {"outil": "talk"})
        self.assertFalse(Visio.objects.get().envoyee_au_client)
        self.assertEqual(mail.outbox, [])
        self.assertTrue(self.t.messages.filter(type="systeme", texte__contains="Visio Nextcloud Talk créée :").exists())

    def test_panne_de_nextcloud(self):
        with mock.patch.object(Connecteur, "requete", side_effect=ErreurConnecteur("Nextcloud Talk ne répond pas (délai).")):
            r = self.client.post(f"/support/visio/ticket/{self.t.numero}/", {"outil": "talk", "envoyer": "1"}, follow=True)
        self.assertContains(r, "Visio non créée")
        self.assertFalse(Visio.objects.exists())
        self.assertEqual(mail.outbox, [])

    def test_module_support_requis(self):
        from django.contrib.auth.models import User
        self.client.force_login(User.objects.create_user("vendeur", password="x", is_staff=True))
        self.assertEqual(self.client.post(f"/support/visio/ticket/{self.t.numero}/").status_code, 403)
        self.assertFalse(Visio.objects.exists())


@mock.patch.dict(os.environ, {"INTEGRATION_ZOOM_CLIENT_SECRET": "secret-de-test"})
class ZoomTests(Base):
    def setUp(self):
        super().setUp()
        activer("zoom", account_id="compte-1", client_id="id-psa", utilisateur="commercial@exemple.fr")

    def test_connexion(self):
        ok, message = tester(connecteur("zoom"))
        self.assertTrue(ok, message)
        methode, url, kw = self.appels[0]
        self.assertEqual(url, "https://zoom.us/oauth/token")
        self.assertEqual(kw["auth_basique"], ("id-psa", "secret-de-test"))
        self.assertEqual(kw["donnees"], {"grant_type": "account_credentials", "account_id": "compte-1"})

    def test_droit_manquant(self):
        with mock.patch.object(Connecteur, "requete", fausse_api([], droits="user:read:user:admin")):
            ok, message = tester(connecteur("zoom"))
        self.assertFalse(ok)
        self.assertIn("meeting:write:meeting:admin", message)

    def test_reunion_immediate_et_jeton_en_cache(self):
        c = connecteur("zoom")
        self.assertEqual(c.creer_reunion("ASK-0001 · Outlook"), ("85512345678", "https://zoom.us/j/85512345678?pwd=abc"))
        c.creer_reunion("ASK-0002")
        self.assertEqual(sum(1 for a in self.appels if a[1] == "https://zoom.us/oauth/token"), 1)
        methode, url, kw = self.appels[1]
        self.assertEqual(url, "https://api.zoom.us/v2/users/commercial@exemple.fr/meetings")
        self.assertEqual(kw["json_corps"]["type"], 1)
        self.assertEqual(kw["json_corps"]["duration"], 30)
        self.assertNotIn("start_time", kw["json_corps"])

    def test_jeton_expire_un_seul_nouvel_essai(self):
        connecteur("zoom").jeton_acces()
        with mock.patch.object(Connecteur, "requete", fausse_api(self.appels, refus=[True])):
            connecteur("zoom").creer_reunion("ASK-0001")
        self.assertEqual(sum(1 for a in self.appels if a[1] == "https://zoom.us/oauth/token"), 2)

    def test_secret_absent(self):
        with mock.patch.dict(os.environ, {"INTEGRATION_ZOOM_CLIENT_SECRET": ""}):
            self.assertEqual(connecteur("zoom").manquants(), ["Client Secret"])

    @override_settings(**NEXTCLOUD)
    def test_deux_outils_un_seul_panneau(self):
        activer("talk")
        r = self.client.get(f"/support/{self.t.numero}/")
        self.assertEqual(r.content.decode().count('id="visio"'), 1)
        self.assertContains(r, '<option value="talk">Nextcloud Talk</option>')
        self.assertEqual([o.code for o in outils.actifs()], ["talk", "zoom"])
        activer("zoom", account_id="compte-1", client_id="id-psa", par_defaut=True)
        self.assertEqual([o.code for o in outils.actifs()], ["zoom", "talk"])
        with self.captureOnCommitCallbacks(execute=True):
            self.client.post(f"/support/visio/ticket/{self.t.numero}/", {"outil": "zoom", "envoyer": "1"})
        self.assertEqual(Visio.objects.get().outil, "zoom")
        self.assertIn("https://zoom.us/j/85512345678", mail.outbox[0].body)


@override_settings(**NEXTCLOUD)
@mock.patch.dict(os.environ, {"INTEGRATION_ZOOM_CLIENT_SECRET": "secret-de-test"})
class RendezVousTests(Base):
    def setUp(self):
        super().setUp()
        from droits.models import GroupeAuthentik
        GroupeAuthentik.objects.get_or_create(nom="Sales")[0].membres.add(self.camille)
        activer("zoom", account_id="compte-1", client_id="id-psa")
        self.bc = BonCommande.objects.create(client=self.pro, objet="Refonte du réseau")
        debut = timezone.now() + timedelta(days=2)
        self.rdv = RendezVous.objects.create(bon_commande=self.bc, debut=debut, fin=debut + timedelta(minutes=90),
                                             uid="psa-test@exemple.fr", agenda_ok=True)

    def test_bouton_puis_lien(self):
        self.assertContains(self.client.get(f"/commandes/{self.bc.pk}/"), "Ajouter une visio")
        with mock.patch("commandes.agenda.urlopen") as ouvrir:
            r = self.client.post(f"/commandes/rdv/{self.rdv.pk}/visio/", {"outil": "zoom"})
        self.assertRedirects(r, f"/commandes/{self.bc.pk}/", fetch_redirect_response=False)
        corps = self.appels[-1][2]["json_corps"]
        self.assertEqual((corps["type"], corps["duration"]), (2, 90))
        self.assertEqual(corps["start_time"], self.rdv.debut.strftime("%Y-%m-%dT%H:%M:%SZ"))
        v = Visio.objects.get()
        self.assertEqual((v.rendez_vous, v.ticket), (self.rdv, None))
        # L'événement de l'agenda Nextcloud est réécrit avec le lien.
        ics = ouvrir.call_args[0][0].data.decode().replace("\r\n ", "")
        self.assertIn("Visio Zoom : https://zoom.us/j/85512345678?pwd=abc", ics)
        page = self.client.get(f"/commandes/{self.bc.pk}/")
        self.assertContains(page, "Visio Zoom")
        self.assertNotContains(page, "Ajouter une visio")

    def test_rdv_de_caldiy_pas_reecrit(self):
        RendezVous.objects.filter(pk=self.rdv.pk).update(agenda_ok=False, source="caldiy")
        with mock.patch("commandes.agenda.urlopen") as ouvrir:
            self.client.post(f"/commandes/rdv/{self.rdv.pk}/visio/", {"outil": "zoom"})
        ouvrir.assert_not_called()
        self.assertTrue(Visio.objects.exists())

    def test_sans_outil_pas_de_bouton(self):
        Integration.objects.update(active=False)
        self.assertNotContains(self.client.get(f"/commandes/{self.bc.pk}/"), "Ajouter une visio")
