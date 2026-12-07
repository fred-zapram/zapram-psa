"""Connecteur UniFi : réponses de l'API Site Manager simulées (aucun appel réseau)."""
import io
import json
import os
import urllib.error
from datetime import timedelta
from unittest import mock

from django.contrib.auth import get_user_model
from django.test import TestCase
from django.utils import timezone

from clients.models import Client
from integrations.execution import lancer, tester
from integrations.models import Integration, LienExterne
from integrations.registre import classe, connecteur
from integrations_unifi import api
from integrations_unifi.models import CleUniFi

User = get_user_model()
CLE = "cle-de-test-unifi"
ENV = {"INTEGRATION_UNIFI_CLE": CLE}


class FausseReponse(io.BytesIO):
    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False


def site_api(site_id, host_id, desc, name="default", **counts):
    return {"siteId": site_id, "hostId": host_id,
            "meta": {"desc": desc, "name": name, "timezone": "Europe/Paris", "gatewayMac": "aa:bb"},
            "statistics": {"counts": {"totalDevice": 3, "offlineDevice": 0, "wifiClient": 8, "wiredClient": 4,
                                      "pendingUpdateDevice": 0, "criticalNotification": 0, **counts},
                           "gateway": {"shortname": "UCGULTRA"}, "internetIssues": [],
                           "ispInfo": {"name": "Orange", "organization": "Orange SA"},
                           "percentages": {"wanUptime": 99.5}},
            "permission": "admin", "isOwner": True}


def appareil(nom, statut="online", **autres):
    return {"id": nom.upper(), "mac": "F4E2C6C23F13", "name": nom, "model": "U7 Pro", "shortname": "U7PRO",
            "ip": "192.168.1.20", "productLine": "network", "status": statut, "version": "7.0.66",
            "firmwareStatus": "upToDate", "updateAvailable": None, "isConsole": False, **autres}


class FausseAPI:
    """Simule api.ui.com : répond selon le chemin, avec pagination sur /v1/sites."""

    def __init__(self, sites=None, appareils=None, hotes=None, erreur=None):
        self.sites = sites or []
        self.appareils = appareils or []
        self.hotes = hotes if hotes is not None else [{"id": "H1"}]
        self.erreur = erreur
        self.appels = []

    def __call__(self, demande, timeout=None):
        self.appels.append(demande)
        if self.erreur:
            raise self.erreur
        chemin, _, requete = demande.full_url.partition("?")
        if chemin.endswith("/v1/hosts"):
            corps = {"data": self.hotes, "httpStatusCode": 200}
        elif chemin.endswith("/v1/sites"):
            # Deux pages : premier site, puis le reste.
            if "nextToken=page2" in requete:
                corps = {"data": self.sites[1:], "httpStatusCode": 200}
            else:
                corps = {"data": self.sites[:1], "httpStatusCode": 200,
                         "nextToken": "page2" if len(self.sites) > 1 else None}
        elif chemin.endswith("/v1/devices"):
            corps = {"data": self.appareils, "httpStatusCode": 200}
        else:
            raise AssertionError(f"Chemin inattendu {chemin}")
        return FausseReponse(json.dumps(corps).encode())


def erreur_http(code, corps=b"{}"):
    return urllib.error.HTTPError("https://api.ui.com/v1/hosts", code, "x", {}, io.BytesIO(corps))


class Base(TestCase):
    def setUp(self):
        self.integration = Integration.objects.create(code="unifi", active=True)
        self.c = classe("unifi")(self.integration)
        self.dupont = Client.objects.create(nom="Dupont SARL", statut=Client.Statut.CLIENT)

    def api(self, **kw):
        fausse = FausseAPI(**kw)
        return fausse, mock.patch("urllib.request.urlopen", side_effect=fausse)


@mock.patch.dict(os.environ, ENV)
class ConnecteurTests(Base):
    def test_declaration(self):
        self.assertEqual(self.c.nom, "UniFi")
        self.assertEqual(self.c.variable_secret(self.c.secrets[0]), "INTEGRATION_UNIFI_CLE")
        self.assertEqual(self.c.fichier_coffre(self.c.secrets[0]), "psa-unifi-cle.txt")
        self.assertEqual(self.c.manquants(), [])

    @mock.patch.dict(os.environ, {"INTEGRATION_UNIFI_CLE": ""})
    def test_sans_cle_pas_d_appel(self):
        fausse, patch = self.api()
        with patch:
            ok, message = tester(self.c)
        self.assertFalse(ok)
        self.assertIn("Clé d'API", message)
        self.assertEqual(fausse.appels, [])

    def test_test_de_connexion_envoie_la_cle_dans_l_entete(self):
        fausse, patch = self.api(sites=[site_api("S1", "H1", "Siège"), site_api("S2", "H2", "Atelier")],
                                 hotes=[{"id": "H1"}, {"id": "H2"}])
        with patch:
            ok, message = tester(self.c)
        self.assertTrue(ok, message)
        self.assertEqual(message, "Connecté à UniFi : 2 consoles, 2 sites.")
        demande = fausse.appels[0]
        self.assertEqual(demande.get_header("X-api-key"), CLE)
        self.assertTrue(demande.full_url.startswith("https://api.ui.com/v1/hosts?pageSize=100"))
        self.integration.refresh_from_db()
        self.assertEqual(self.integration.statut, "ok")
        self.assertNotIn(CLE, self.integration.message)

    def test_cle_refusee(self):
        fausse, patch = self.api(erreur=erreur_http(401, b'{"code":"unauthorized","message":"Unauthorized"}'))
        with patch:
            ok, message = tester(self.c)
        self.assertFalse(ok)
        self.assertIn("refuse l'accès (401)", message)
        self.assertNotIn(CLE, message)

    def test_limite_d_appels(self):
        fausse, patch = self.api(erreur=erreur_http(429))
        with patch:
            ok, message = tester(self.c)
        self.assertFalse(ok)
        self.assertIn("429", message)

    def test_aucune_console(self):
        fausse, patch = self.api(hotes=[])
        with patch:
            ok, message = tester(self.c)
        self.assertFalse(ok)
        self.assertIn("aucune console", message)

    def test_injoignable(self):
        fausse, patch = self.api(erreur=urllib.error.URLError("Name or service not known"))
        with patch:
            ok, message = tester(self.c)
        self.assertFalse(ok)
        self.assertIn("ne répond pas", message)


@mock.patch.dict(os.environ, ENV)
class SynchroTests(Base):
    def sites(self):
        code = self.dupont.code_client
        return [site_api("S1", "H1", f"Dupont {code}", offlineDevice=1),
                site_api("S2", "H2", "Cabinet Martin"),
                site_api("S3", "H2", "Cabinet Martin annexe")]

    def appareils(self):
        return [{"hostId": "H1", "hostName": "ucg.dupont", "updatedAt": "2026-12-01T10:00:00Z",
                 "devices": [appareil("Borne accueil"), appareil("Switch baie", statut="offline"),
                             appareil("Passerelle", isConsole=True, updateAvailable="4.2.0")]},
                {"hostId": "H2", "hostName": "udm.martin", "devices": [appareil("Borne")]}]

    def synchro(self, **kw):
        fausse, patch = self.api(sites=kw.get("sites", self.sites()), appareils=self.appareils())
        with patch:
            journal = lancer(self.c, "sites")
        return fausse, journal

    def test_synchro_cree_les_sites_et_rattache_par_code_client(self):
        fausse, journal = self.synchro()
        self.assertEqual(journal.statut, "ok", journal.message)
        self.assertEqual(journal.crees, 3)
        # Pagination suivie : deux pages de sites.
        self.assertTrue(any("nextToken=page2" in d.full_url for d in fausse.appels))
        dupont = LienExterne.objects.get(integration="unifi", genre="site", id_externe="H1/S1")
        self.assertEqual(dupont.client, self.dupont)
        self.assertEqual(dupont.donnees["hors_ligne"], 1)
        self.assertEqual(dupont.donnees["fai"], "Orange")
        # Console à un seul site : ses équipements y sont rangés, hors ligne d'abord.
        self.assertEqual([e["nom"] for e in dupont.donnees["detail"]], ["Switch baie", "Borne accueil", "Passerelle"])
        self.assertTrue(dupont.donnees["detail"][2]["maj"])
        # Console à deux sites : pas de détail (l'API ne dit pas quel équipement est sur quel site).
        annexe = LienExterne.objects.get(id_externe="H2/S3")
        self.assertIsNone(annexe.client)
        self.assertEqual(annexe.donnees["detail"], [])
        self.assertIn("2 sites à rattacher à un client.", [d["texte"] for d in journal.details])
        for d in fausse.appels:
            self.assertNotIn(CLE, d.full_url)

    def test_seconde_synchro_met_a_jour_sans_toucher_au_rattachement_manuel(self):
        self.synchro()
        martin = Client.objects.create(nom="Cabinet Martin")
        LienExterne.objects.filter(id_externe="H2/S2").update(client=martin)
        _, journal = self.synchro()
        self.assertEqual((journal.crees, journal.mis_a_jour), (0, 3))
        self.assertEqual(LienExterne.objects.get(id_externe="H2/S2").client, martin)

    def test_site_disparu_signale(self):
        self.synchro()
        _, journal = self.synchro(sites=self.sites()[:2])
        self.assertEqual(journal.ignores, 1)
        self.assertTrue(any("n'apparaît plus" in d["texte"] for d in journal.details))
        self.assertTrue(LienExterne.objects.filter(id_externe="H2/S3").exists())

    def test_code_client_inconnu(self):
        _, journal = self.synchro(sites=[site_api("S9", "H9", "Inconnu CU9901-9999")])
        self.assertIsNone(LienExterne.objects.get(id_externe="H9/S9").client)
        self.assertTrue(any("inconnu dans le PSA" in d["texte"] for d in journal.details))

    def test_desactive_pas_de_synchro(self):
        Integration.objects.filter(pk=self.integration.pk).update(active=False)
        self.c = connecteur("unifi")
        fausse, journal = self.synchro()
        self.assertEqual(journal.statut, "erreur")
        self.assertEqual(fausse.appels, [])


class FonctionsTests(TestCase):
    def test_etat(self):
        self.assertEqual(api.etat({"hors_ligne": 2}), ("alerte", "2 hors ligne"))
        self.assertEqual(api.etat({"incidents_internet": 1})[0], "alerte")
        self.assertEqual(api.etat({"mises_a_jour": 1}), ("attention", "Mise à jour en attente"))
        self.assertEqual(api.etat({}), ("ok", "Tout est en ligne"))

    def test_code_client(self):
        self.assertEqual(api.code_client({"nom": "Boulangerie cu2612-0042"}), "CU2612-0042")
        self.assertEqual(api.code_client({"nom": "Sans code", "nom_interne": "x"}), "")

    def test_reponse_incomplete(self):
        s = api.site({"siteId": "S", "hostId": "H"})
        self.assertEqual((s["nom"], s["equipements"], s["disponibilite_wan"]), ("Site sans nom", 0, None))

    def test_pagination_qui_boucle(self):
        appels = []

        def requete(url, params):
            appels.append(dict(params))
            return {"data": [1], "nextToken": "toujours"}
        self.assertEqual(len(api.liste(requete, "/v1/sites")), 2)
        self.assertEqual(len(appels), 2)


@mock.patch.dict(os.environ, ENV)
class EcransTests(Base):
    def setUp(self):
        super().setUp()
        self.camille = User.objects.create_user("camille", password="x", is_staff=True, is_superuser=True)
        self.client.force_login(self.camille)
        self.lien = LienExterne.objects.create(
            integration="unifi", genre="site", id_externe="H1/S1", libelle="Siège Dupont", vu_le=timezone.now(),
            donnees=api.assembler([site_api("S1", "H1", "Siège Dupont", offlineDevice=1)],
                                  [{"hostId": "H1", "devices": [appareil("Switch baie", statut="offline")]}])[0])

    def test_rattacher_puis_panneau_sur_la_fiche(self):
        fiche = self.client.get(f"/clients/{self.dupont.pk}/")
        self.assertNotContains(fiche, "Réseau UniFi")
        r = self.client.post(f"/integrations/unifi/rattacher/{self.lien.pk}/", {"client": self.dupont.pk})
        self.assertEqual(r.status_code, 302)
        self.lien.refresh_from_db()
        self.assertEqual(self.lien.client, self.dupont)
        fiche = self.client.get(f"/clients/{self.dupont.pk}/")
        self.assertContains(fiche, "Réseau UniFi")
        self.assertContains(fiche, "Siège Dupont")
        self.assertContains(fiche, "1 hors ligne")
        self.assertContains(fiche, "Switch baie")
        self.assertContains(fiche, "https://unifi.ui.com/consoles/H1/network/default/dashboard")
        self.client.post(f"/integrations/unifi/rattacher/{self.lien.pk}/", {"client": ""})
        self.lien.refresh_from_db()
        self.assertIsNone(self.lien.client)

    def test_site_plus_vu(self):
        LienExterne.objects.filter(pk=self.lien.pk).update(client=self.dupont, vu_le=timezone.now() - timedelta(days=3))
        self.assertContains(self.client.get(f"/clients/{self.dupont.pk}/"), "Plus vu dans UniFi")

    def test_liste_et_onglets(self):
        r = self.client.get("/integrations/unifi/")
        self.assertContains(r, "Siège Dupont")
        self.assertContains(r, "À rattacher")
        r = self.client.get("/integrations/unifi/?vue=alertes")
        self.assertContains(r, "Siège Dupont")

    def test_relire_maintenant(self):
        fausse = FausseAPI(sites=[site_api("S1", "H1", "Siège Dupont")])
        with mock.patch("urllib.request.urlopen", side_effect=fausse):
            r = self.client.post("/integrations/unifi/actualiser/", follow=True)
        self.assertContains(r, "Sites UniFi relus")
        self.lien.refresh_from_db()
        self.assertEqual(self.lien.donnees["hors_ligne"], 0)

    def test_module_support_ferme(self):
        jp = User.objects.create_user("ak-jp", password="x", is_staff=True)
        self.client.force_login(jp)
        self.assertEqual(self.client.get("/integrations/unifi/").status_code, 403)
        LienExterne.objects.filter(pk=self.lien.pk).update(client=self.dupont)
        self.assertNotContains(self.client.get(f"/clients/{self.dupont.pk}/"), "Réseau UniFi")

    def test_desactive_404(self):
        Integration.objects.filter(code="unifi").update(active=False)
        jp = User.objects.create_user("ak-jp", password="x", is_staff=True)
        self.client.force_login(jp)
        self.assertEqual(self.client.get("/integrations/unifi/").status_code, 404)


class NomsConsoleTests(TestCase):
    """UniFi nomme « Default » le site unique de chaque console : on affiche le nom de la console."""

    def test_site_default_prend_le_nom_de_la_console(self):
        s = api.assembler([site_api("S1", "H1", "Default")],
                          [{"hostId": "H1", "hostName": "UCG Dupont CU2612-0042", "devices": []}])[0]
        self.assertEqual(s["nom"], "UCG Dupont CU2612-0042")
        self.assertEqual(s["console"], "UCG Dupont CU2612-0042")
        self.assertEqual(api.code_client(s), "CU2612-0042")

    def test_site_nomme_garde_son_nom(self):
        s = api.assembler([site_api("S1", "H1", "Atelier")], [{"hostId": "H1", "hostName": "UDM", "devices": []}])[0]
        self.assertEqual(s["nom"], "Atelier")

    def test_console_a_plusieurs_sites(self):
        sites = api.assembler([site_api("S1", "H1", "Default"), site_api("S2", "H1", "Annexe")],
                              [{"hostId": "H1", "hostName": "Contrôleur", "devices": []}])
        self.assertEqual([s["nom"] for s in sites], ["Contrôleur", "Contrôleur · Annexe"])

    def test_sans_nom_de_console(self):
        s = api.assembler([site_api("S1", "H1", "Default")], [])[0]
        self.assertEqual(s["nom"], "Default")


class APIParCle:
    """Simule api.ui.com avec une clé par organisation UniFi : chaque clé voit ses propres consoles."""

    def __init__(self, par_cle):
        self.par_cle = par_cle  # {clé: FausseAPI ou HTTPError}
        self.cles = []

    def __call__(self, demande, timeout=None):
        cle = demande.get_header("X-api-key")
        self.cles.append(cle)
        cible = self.par_cle[cle]
        if isinstance(cible, Exception):
            raise cible
        return cible(demande, timeout)


@mock.patch.dict(os.environ, {"INTEGRATION_UNIFI_CLE": "cle-org-a, cle-org-b\ncle-org-a"})
class PlusieursClesTests(Base):
    def fausse(self, b=None):
        return APIParCle({
            "cle-org-a": FausseAPI(sites=[site_api("S1", "H1", "Siège A")], hotes=[{"id": "H1"}],
                                   appareils=[{"hostId": "H1", "devices": [appareil("Borne A")]}]),
            "cle-org-b": b or FausseAPI(sites=[site_api("S1", "H2", "Siège B"), site_api("S2", "H2", "Annexe B"),
                                               site_api("S1", "H1", "Siège A")],
                                        hotes=[{"id": "H2"}, {"id": "H1"}],
                                        appareils=[{"hostId": "H2", "devices": [appareil("Borne B")]}]),
        })

    def test_cles_lues_sans_doublon(self):
        self.assertEqual(api.cles(" a, b;c\n\na  "), ["a", "b", "c"])
        self.assertEqual([v for _n, v in self.c.cles()], ["cle-org-a", "cle-org-b"])

    def test_test_de_connexion_cumule_les_organisations(self):
        fausse = self.fausse()
        with mock.patch("urllib.request.urlopen", side_effect=fausse):
            ok, message = tester(self.c)
        self.assertTrue(ok, message)
        self.assertEqual(message, "Connecté à UniFi : 2 consoles, 3 sites (2 clés).")
        self.assertEqual(set(fausse.cles), {"cle-org-a", "cle-org-b"})

    def test_synchro_cumule_les_organisations(self):
        with mock.patch("urllib.request.urlopen", side_effect=self.fausse()):
            journal = lancer(self.c, "sites")
        self.assertEqual(journal.statut, "ok", journal.message)
        ids = set(LienExterne.objects.filter(integration="unifi").values_list("id_externe", flat=True))
        self.assertEqual(ids, {"H1/S1", "H2/S1", "H2/S2"})

    def test_cle_refusee_nommee_par_son_numero(self):
        with mock.patch("urllib.request.urlopen", side_effect=self.fausse(b=erreur_http(403))):
            ok, message = tester(self.c)
        self.assertFalse(ok)
        self.assertIn("Clé « secret du serveur n° 2 »", message)
        self.assertNotIn("cle-org-b", message)


@mock.patch.dict(os.environ, {"INTEGRATION_UNIFI_CLE": ""})
class ClesAEcranTests(Base):
    """Réglages › Intégrations › UniFi : clés collées à l'écran, vérifiées, chiffrées, jamais réaffichées."""

    def setUp(self):
        super().setUp()
        self.admin = User.objects.create_user("camille", password="x", is_staff=True, is_superuser=True)
        self.client.force_login(self.admin)

    def ajouter(self, libelle, cle, fausse):
        with mock.patch("urllib.request.urlopen", side_effect=fausse):
            return self.client.post("/reglages/integrations/unifi/cles/ajouter/", {"libelle": libelle, "cle": cle},
                                    follow=True)

    def test_sans_aucune_cle_a_configurer(self):
        self.assertTrue(any("Clés API UniFi" in str(m) for m in self.c.manquants()))
        self.assertContains(self.client.get("/reglages/integrations/unifi/"), "Aucune clé saisie ici")

    def test_ajout_verifie_chiffre_et_masque(self):
        valeur = "cle-apia-1234567890-wxyz"
        r = self.ajouter("APIA", valeur, APIParCle({valeur: FausseAPI(sites=[site_api("S1", "H1", "APIA")])}))
        self.assertContains(r, "Clé « APIA » ajoutée")
        self.assertContains(r, "••••wxyz")
        self.assertNotContains(r, valeur)
        cle = CleUniFi.objects.get()
        self.assertNotIn(valeur, cle.chiffree)
        self.assertEqual(cle.valeur, valeur)
        self.assertEqual((cle.statut, cle.consoles, cle.sites, cle.ajoutee_par), ("ok", 1, 1, self.admin))
        self.assertEqual(self.c.manquants(), [])
        self.assertEqual(self.c.cles(), [("APIA", valeur)])

    def test_cle_refusee_pas_enregistree(self):
        r = self.ajouter("BD", "mauvaise", APIParCle({"mauvaise": erreur_http(401)}))
        self.assertContains(r, "Clé non enregistrée")
        self.assertFalse(CleUniFi.objects.exists())

    def test_doublon_refuse(self):
        fausse = APIParCle({"k1": FausseAPI()})
        self.ajouter("APIA", "k1", fausse)
        r = self.ajouter("Autre", "k1", fausse)
        self.assertContains(r, "déjà enregistrée")
        self.assertEqual(CleUniFi.objects.count(), 1)

    def test_synchro_lit_toutes_les_cles_de_l_ecran(self):
        for nom, valeur in (("A", "ka"), ("B", "kb")):
            cle = CleUniFi(libelle=nom)
            cle.valeur = valeur
            cle.save()
        fausse = APIParCle({"ka": FausseAPI(sites=[site_api("S1", "H1", "A")]),
                            "kb": FausseAPI(sites=[site_api("S1", "H2", "B")], hotes=[{"id": "H2"}])})
        with mock.patch("urllib.request.urlopen", side_effect=fausse):
            journal = lancer(self.c, "sites")
        self.assertEqual(journal.statut, "ok", journal.message)
        self.assertEqual(LienExterne.objects.filter(integration="unifi").count(), 2)

    def test_verifier_puis_retirer(self):
        cle = CleUniFi(libelle="APIA")
        cle.valeur = "ka"
        cle.save()
        with mock.patch("urllib.request.urlopen", side_effect=APIParCle({"ka": erreur_http(403)})):
            r = self.client.post(f"/reglages/integrations/unifi/cles/{cle.pk}/verifier/", follow=True)
        self.assertContains(r, "(403)")
        cle.refresh_from_db()
        self.assertEqual(cle.statut, "erreur")
        r = self.client.post(f"/reglages/integrations/unifi/cles/{cle.pk}/supprimer/", follow=True)
        self.assertContains(r, "retirée du PSA")
        self.assertFalse(CleUniFi.objects.exists())

    def test_reserve_aux_administrateurs(self):
        self.client.force_login(User.objects.create_user("jp", password="x", is_staff=True))
        r = self.client.post("/reglages/integrations/unifi/cles/ajouter/", {"libelle": "A", "cle": "k"})
        self.assertNotEqual(r.status_code, 200)
        self.assertFalse(CleUniFi.objects.exists())

    def test_cle_illisible_apres_changement_de_secret_key(self):
        cle = CleUniFi(libelle="APIA")
        cle.valeur = "ka"
        cle.save()
        with self.settings(SECRET_KEY="autre", SECRET_KEY_FALLBACKS=[]):
            self.assertEqual(CleUniFi.objects.get().valeur, "")
            self.assertEqual(self.c.cles(), [])
