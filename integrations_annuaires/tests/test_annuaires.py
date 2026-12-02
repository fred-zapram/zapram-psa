"""Annuaires clients : Entra ID, Google Workspace, SCIM et règles communes (aucun appel réseau)."""
import json
import os
from unittest import mock

from django.contrib.auth.models import User
from django.test import TestCase, override_settings

from clients.models import Client, Contact
from droits.models import GroupeAuthentik
from integrations.base import ErreurConnecteur
from integrations.execution import lancer
from integrations.models import Integration
from integrations.registre import connecteur
from integrations_annuaires import entra, google
from integrations_annuaires.commun import Personne, appliquer, appliquer_personne
from integrations_annuaires.models import MembreAnnuaire, SourceAnnuaire
from support.models import AccesPortail

SCIM = "/integrations/annuaires/scim/v2"


def activer(**reglages):
    Integration.objects.update_or_create(code="annuaires", defaults={"active": True, "reglages": reglages})


def personne(i, actif=True, **autres):
    valeurs = {"email": f"p{i}@duval.fr", "prenom": f"Prénom{i}", "nom": f"Nom{i}", **autres}
    return Personne(id_externe=f"id-{i}", actif=actif, **valeurs)


class Base(TestCase):
    def setUp(self):
        self.duval = Client.objects.create(nom="Duval SARL", statut="client")
        self.source = SourceAnnuaire.objects.create(client=self.duval, type="entra", locataire="duval.fr")


class Regles(Base):
    def test_creation_puis_mise_a_jour_sans_effacer(self):
        appliquer(self.source, [personne(1, fonction="Comptable", telephone="04 65 71 00 01")])
        c = Contact.objects.get(email="p1@duval.fr")
        self.assertEqual((c.prenom, c.nom, c.role), ("Prénom1", "Nom1", "Comptable"))
        self.assertIn(self.duval, c.clients.all())
        self.assertTrue(c.synchronise)
        bilan = appliquer(self.source, [personne(1, nom="Martin", telephone="")])
        c.refresh_from_db()
        self.assertEqual((c.nom, c.telephone, c.role), ("Martin", "04 65 71 00 01", "Comptable"))
        self.assertEqual(bilan.mis_a_jour, 1)

    def test_rapprochement_par_email_d_un_contact_existant(self):
        existant = Contact.objects.create(nom="Ancien", email="P2@duval.fr")
        existant.clients.add(self.duval)
        appliquer(self.source, [personne(2)])
        self.assertEqual(Contact.objects.count(), 1)
        self.assertEqual(MembreAnnuaire.objects.get().contact, existant)

    def test_sans_creation_les_inconnus_sont_ignores(self):
        self.source.creer_contacts = False
        self.source.save()
        bilan = appliquer(self.source, [personne(3)])
        self.assertEqual((Contact.objects.count(), bilan.ignores), (0, 1))

    def test_depart_coupe_le_portail_puis_retour(self):
        appliquer(self.source, [personne(1), personne(2)])
        c1 = Contact.objects.get(email="p1@duval.fr")
        compte = User.objects.create_user("p1")
        AccesPortail.objects.create(utilisateur=compte, contact=c1)
        bilan = appliquer(self.source, [personne(2)])  # p1 absent : parti
        c1.refresh_from_db()
        self.assertTrue(c1.parti)
        self.assertFalse(AccesPortail.objects.get().actif)
        self.assertEqual(bilan.partis, 1)
        self.assertTrue(Contact.objects.filter(pk=c1.pk).exists())  # jamais supprimé
        bilan = appliquer(self.source, [personne(1), personne(2)])
        c1.refresh_from_db()
        self.assertFalse(c1.parti)
        self.assertEqual(bilan.revenus, 1)
        self.assertFalse(AccesPortail.objects.get().actif)  # réouverture à la main seulement

    def test_compte_desactive_jamais_vu_ignore(self):
        bilan = appliquer(self.source, [personne(1), personne(9, actif=False)])
        self.assertEqual((Contact.objects.count(), bilan.ignores), (1, 1))

    def test_liste_vide_refusee_par_precaution(self):
        appliquer(self.source, [personne(1)])
        with self.assertRaises(ErreurConnecteur):
            appliquer(self.source, [])
        self.assertFalse(Contact.objects.get().parti)

    def test_contact_parti_ne_peut_pas_s_inscrire_au_portail(self):
        from support.public import eligible
        appliquer(self.source, [personne(1), personne(2)])
        appliquer(self.source, [personne(2)])
        self.assertIsNone(eligible("p1@duval.fr"))
        self.assertIsNotNone(eligible("p2@duval.fr"))


class Reponse:
    def __init__(self, corps):
        self.corps = corps


@mock.patch.dict(os.environ, {"INTEGRATION_ANNUAIRES_ENTRA_SECRET": "secret-test"})
class Entra(Base):
    def setUp(self):
        super().setUp()
        activer(entra_client_id="app-psa", entra_url_retour="https://support.exemple.fr/")
        self.appels = []

    def faux_graph(self, utilisateurs, groupes=None):
        def requete(methode, url, **kw):
            self.appels.append((methode, url))
            if "oauth2/v2.0/token" in url:
                self.assertEqual(kw["donnees"]["client_secret"], "secret-test")
                return {"access_token": "jeton-graph"}
            if "/groups?" in url:
                return {"value": groupes or []}
            if "/users?" in url or "transitiveMembers" in url:
                moitie = len(utilisateurs) // 2
                if "page=2" in url:
                    return {"value": utilisateurs[moitie:]}
                return {"value": utilisateurs[:moitie], "@odata.nextLink": "https://graph.microsoft.com/v1.0/users?page=2"}
            if "/organization" in url:
                return {"value": [{"displayName": "Duval SARL"}]}
            raise AssertionError(url)
        return mock.patch("integrations_annuaires.connecteur.Annuaires.requete", side_effect=requete)

    def u(self, i, **autres):
        return {"id": f"guid-{i}", "givenName": f"P{i}", "surname": f"N{i}", "mail": f"u{i}@duval.fr",
                "userPrincipalName": f"u{i}@duval.fr", "jobTitle": "Technicien", "businessPhones": ["0465"],
                "mobilePhone": "0600", "accountEnabled": True, "userType": "Member", **autres}

    def test_synchro_pagine_et_exclut_les_invites(self):
        users = [self.u(1), self.u(2), self.u(3, userType="Guest"), self.u(4, accountEnabled=False)]
        with self.faux_graph(users):
            journal = lancer(connecteur("annuaires"), "annuaires")
        self.assertEqual(journal.statut, "ok", journal.details)
        self.assertEqual(set(Contact.objects.values_list("email", flat=True)), {"u1@duval.fr", "u2@duval.fr"})
        self.assertIn("2 créé(s)", self.source.__class__.objects.get().dernier_resultat)
        self.assertTrue(any("login.microsoftonline.com/duval.fr/" in u for _, u in self.appels))

    def test_groupe_par_nom(self):
        self.source.groupe = "Support Exemple"
        self.source.save()
        with self.faux_graph([self.u(1), self.u(2)], groupes=[{"id": "g-1"}]):
            lancer(connecteur("annuaires"), "annuaires")
        self.assertTrue(any("/groups/g-1/transitiveMembers" in u for _, u in self.appels))

    def test_erreur_d_un_client_notee_sur_sa_fiche(self):
        def refus(methode, url, **kw):
            raise ErreurConnecteur("Annuaires clients refuse l'accès (401).")
        with mock.patch("integrations_annuaires.connecteur.Annuaires.requete", side_effect=refus):
            journal = lancer(connecteur("annuaires"), "annuaires")
        self.source.refresh_from_db()
        self.assertTrue(self.source.en_erreur)
        self.assertEqual(journal.statut, "partiel")

    def test_lien_de_consentement(self):
        lien = entra.lien_consentement(connecteur("annuaires"), self.source)
        self.assertTrue(lien.startswith("https://login.microsoftonline.com/duval.fr/adminconsent?client_id=app-psa"))

    def test_tester_source(self):
        with self.faux_graph([]):
            self.assertIn("Duval SARL", connecteur("annuaires").tester_source(self.source))


class Google(Base):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        from cryptography.hazmat.primitives import serialization
        from cryptography.hazmat.primitives.asymmetric import rsa
        cle = rsa.generate_private_key(public_exponent=65537, key_size=2048)
        cls.pem = cle.private_bytes(serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8,
                                    serialization.NoEncryption()).decode()
        cls.publique = cle.public_key()

    def setUp(self):
        super().setUp()
        self.source.type, self.source.admin_google = "google", "admin@duval.fr"
        self.source.save()
        activer()
        cle = json.dumps({"client_email": "psa@exemple.iam.gserviceaccount.com", "private_key": self.pem,
                          "client_id": "1234567890"})
        self.env = mock.patch.dict(os.environ, {"INTEGRATION_ANNUAIRES_GOOGLE_CLE": cle})
        self.env.start()
        self.addCleanup(self.env.stop)

    def test_synchro_avec_jeton_signe(self):
        import jwt
        recu = {}

        def requete(methode, url, **kw):
            if url == google.JETON:
                recu.update(jwt.decode(kw["donnees"]["assertion"], self.publique, algorithms=["RS256"],
                                       audience=google.JETON))
                return {"access_token": "jeton-google"}
            if "/members" in url:
                return {"members": [{"id": "g1", "type": "USER"}]}
            return {"users": [
                {"id": "g1", "primaryEmail": "anne@duval.fr", "name": {"givenName": "Anne", "familyName": "Roux"},
                 "phones": [{"type": "mobile", "value": "0611"}], "organizations": [{"title": "Gérante", "primary": True}]},
                {"id": "g2", "primaryEmail": "bob@duval.fr", "name": {"givenName": "Bob", "familyName": "Ka"},
                 "suspended": False}]}
        with mock.patch("integrations_annuaires.connecteur.Annuaires.requete", side_effect=requete):
            connecteur("annuaires").synchroniser_source(self.source)
            self.assertEqual(recu["sub"], "admin@duval.fr")
            self.assertEqual(Contact.objects.count(), 2)
            anne = Contact.objects.get(email="anne@duval.fr")
            self.assertEqual((anne.role, anne.mobile), ("Gérante", "0611"))
            self.source.groupe = "support@duval.fr"
            self.source.save()
            connecteur("annuaires").synchroniser_source(self.source)
        self.assertTrue(Contact.objects.get(email="bob@duval.fr").parti)
        self.assertEqual(google.id_client_delegation(connecteur("annuaires")), "1234567890")


class Scim(Base):
    def setUp(self):
        super().setUp()
        activer()
        self.source.type = "scim"
        self.source.save()
        self.jeton = self.source.nouveau_jeton()

    def appel(self, methode, chemin, corps=None, jeton=None):
        return self.client.generic(methode, SCIM + chemin, json.dumps(corps) if corps is not None else "",
                                   content_type="application/scim+json",
                                   HTTP_AUTHORIZATION=f"Bearer {jeton or self.jeton}")

    def creer(self, nom="jdupont@duval.fr", ext="ext-1"):
        return self.appel("POST", "/Users", {
            "schemas": ["urn:ietf:params:scim:schemas:core:2.0:User"], "userName": nom, "externalId": ext,
            "active": True, "name": {"givenName": "Jean", "familyName": "Dupont"}, "title": "Comptable",
            "emails": [{"value": nom, "type": "work", "primary": True}],
            "phoneNumbers": [{"value": "0611", "type": "mobile"}]})

    def test_jeton_seule_l_empreinte_est_gardee(self):
        self.assertNotIn(self.jeton, json.dumps(list(SourceAnnuaire.objects.values()), default=str), "jeton en clair en base")
        self.assertEqual(self.appel("GET", "/Users", jeton="faux").status_code, 401)
        self.assertEqual(self.client.get(SCIM + "/Users").status_code, 401)

    def test_cycle_entra(self):
        r = self.creer()
        self.assertEqual(r.status_code, 201, r.content)
        uid = r.json()["id"]
        c = Contact.objects.get(email="jdupont@duval.fr")
        self.assertEqual((c.prenom, c.role, c.mobile), ("Jean", "Comptable", "0611"))
        self.assertEqual(self.creer().status_code, 409)
        trouve = self.appel("GET", '/Users?filter=userName eq "jdupont@duval.fr"').json()
        self.assertEqual(trouve["totalResults"], 1)
        # Entra envoie des booléens en texte et des chemins filtrés
        r = self.appel("PATCH", f"/Users/{uid}", {"schemas": ["urn:ietf:params:scim:api:messages:2.0:PatchOp"],
            "Operations": [{"op": "Replace", "path": "title", "value": "Directeur"},
                           {"op": "Replace", "path": "active", "value": "False"}]})
        self.assertEqual(r.status_code, 200, r.content)
        c.refresh_from_db()
        self.assertEqual(c.role, "Directeur")
        self.assertTrue(c.parti)
        r = self.appel("PATCH", f"/Users/{uid}", {"Operations": [{"op": "replace", "value": {"active": True}}]})
        c.refresh_from_db()
        self.assertFalse(c.parti)
        self.assertEqual(self.appel("DELETE", f"/Users/{uid}").status_code, 204)
        c.refresh_from_db()
        self.assertTrue(c.parti)
        self.assertEqual(self.appel("GET", f"/Users/{uid}").json()["active"], False)

    def test_put_et_pagination(self):
        for i in range(3):
            self.creer(f"u{i}@duval.fr", f"e{i}")
        page = self.appel("GET", "/Users?startIndex=2&count=1").json()
        self.assertEqual((page["totalResults"], page["itemsPerPage"]), (3, 1))
        uid = page["Resources"][0]["id"]
        r = self.appel("PUT", f"/Users/{uid}", {"userName": "u1@duval.fr", "externalId": "e1", "active": True,
                                                "name": {"givenName": "Ulysse", "familyName": "Un"},
                                                "emails": [{"value": "u1@duval.fr"}]})
        self.assertEqual(r.json()["name"]["givenName"], "Ulysse")

    def test_jeton_d_un_autre_client_cloisonne(self):
        autre = Client.objects.create(nom="Autre", statut="client")
        s2 = SourceAnnuaire.objects.create(client=autre, type="ad")
        j2 = s2.nouveau_jeton()
        uid = self.creer().json()["id"]
        self.assertEqual(self.appel("GET", f"/Users/{uid}", jeton=j2).status_code, 404)
        self.assertEqual(self.appel("GET", "/Users", jeton=j2).json()["totalResults"], 0)

    def test_connecteur_desactive(self):
        Integration.objects.filter(code="annuaires").update(active=False)
        self.assertEqual(self.appel("GET", "/Users").status_code, 404)

    def test_groupes_et_configuration(self):
        self.assertEqual(self.appel("GET", "/Groups").json()["totalResults"], 0)
        self.assertEqual(self.appel("POST", "/Groups", {"displayName": "x"}).status_code, 501)
        self.assertTrue(self.client.get(SCIM + "/ServiceProviderConfig").json()["patch"]["supported"])


@override_settings(INTEGRATIONS_SYNCHRO_EN_FOND=False)
class Ecrans(Base):
    def setUp(self):
        super().setUp()
        activer()
        self.camille = User.objects.create_user("camille", password="x", is_staff=True)
        GroupeAuthentik.objects.get_or_create(nom="IT")[0].membres.add(self.camille)  # module Support
        self.client.force_login(self.camille)

    def test_panneau_et_reglage(self):
        r = self.client.get(f"/clients/{self.duval.pk}/")
        self.assertContains(r, 'id="annuaire"')
        r = self.client.post(f"/integrations/annuaires/clients/{self.duval.pk}/source/",
                             {"type": "ad", "creer_contacts": "on", "couper_portail": "on", "active": "on"})
        self.assertEqual(r.status_code, 302)
        self.assertEqual(SourceAnnuaire.objects.get().type, "ad")

    def test_jeton_affiche_une_fois(self):
        self.source.type = "ad"
        self.source.save()
        r = self.client.post(f"/integrations/annuaires/clients/{self.duval.pk}/jeton/")
        self.assertContains(r, "zps_")
        self.assertEqual(r["Cache-Control"], "no-store")
        fiche = self.client.get(f"/clients/{self.duval.pk}/")
        self.assertNotContains(fiche, "zps_")
        script = self.client.get("/integrations/annuaires/script-active-directory.ps1")
        self.assertIn(b"/integrations/annuaires/scim/v2/", script.content)
        self.assertNotIn(b"__URL_SCIM__", script.content)

    def test_entra_incomplet_refuse(self):
        r = self.client.post(f"/integrations/annuaires/clients/{self.duval.pk}/source/", {"type": "entra"})
        self.assertEqual(r.status_code, 302)
        self.source.refresh_from_db()
        self.assertEqual(self.source.locataire, "duval.fr")  # inchangé

    def test_commercial_sans_module_support(self):
        autre = User.objects.create_user("commercial", password="x", is_staff=True)
        self.client.force_login(autre)
        r = self.client.post(f"/integrations/annuaires/clients/{self.duval.pk}/tester/")
        self.assertEqual(r.status_code, 403)
