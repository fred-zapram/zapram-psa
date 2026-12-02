"""Prise en main (RustDesk, TeamViewer, AnyDesk) : postes, bouton « Prendre la main » du ticket, ID donné sur le portail."""
from unittest import mock

from django.contrib.auth.models import User
from django.core.cache import cache
from django.core.exceptions import ValidationError
from django.test import TestCase, override_settings

from chrono import services as chrono_services
from integrations.models import Integration
from integrations.registre import connecteur
from prise_en_main.models import Poste, id_lisible, normaliser_id
from support import services
from support.models import Ticket
from support.oidc import relier_contact
from support.tests.outils import donnees
from support.tests.test_portail_entreprise import inviter
from support.tests.test_portail_public import STOCKAGE, incident

HOTE = {"HTTP_HOST": "support.exemple.fr"}


def activer(code="rustdesk", **reglages):
    base = {"serveur": "rustdesk.exemple.fr"} if code == "rustdesk" else {}
    return Integration.objects.update_or_create(
        code=code, defaults={"active": True, "reglages": {**base, **reglages}})[0]


class IdTests(TestCase):
    def test_normaliser(self):
        self.assertEqual(normaliser_id(" 123 456 789 "), "123456789")
        self.assertEqual(normaliser_id("1 234.567.890"), "1234567890")
        self.assertEqual(normaliser_id("poste_accueil"), "poste_accueil")
        with self.assertRaises(ValidationError):
            normaliser_id("Azerty123", chiffres_seuls=True)
        self.assertEqual(normaliser_id("Exemple-Accueil@AD", "anydesk"), "exemple-accueil@ad")
        with self.assertRaises(ValidationError):
            normaliser_id("poste_accueil", "teamviewer")
        for faux in ("", "12", "123 456 789 <script>", "rustdesk://123456789"):
            with self.assertRaises(ValidationError):
                normaliser_id(faux)

    def test_lisible(self):
        self.assertEqual(id_lisible("123456789"), "123 456 789")
        self.assertEqual(id_lisible("1234567890"), "1 234 567 890")
        self.assertEqual(id_lisible("poste_accueil"), "poste_accueil")

    def test_lien(self):
        activer()
        c = connecteur("rustdesk")
        self.assertEqual(c.lien("123456789"), "rustdesk://connection/new/123456789")
        activer(format_lien="rustdesk://{id}")
        self.assertEqual(connecteur("rustdesk").lien("123456789"), "rustdesk://123456789")
        # Un format qui ne serait pas rustdesk:// est ignoré (pas de lien javascript: ou http: sur la fiche).
        activer(format_lien="javascript:alert({id})")
        self.assertEqual(connecteur("rustdesk").lien("123456789"), "rustdesk://connection/new/123456789")


class TestConnexionTests(TestCase):
    def test_serveur_joignable(self):
        activer(serveur="https://rustdesk.exemple.fr/")
        c = connecteur("rustdesk")
        with mock.patch("integrations_rustdesk.connecteur.socket.create_connection") as cc:
            self.assertIn("rustdesk.exemple.fr joignable", c.tester_connexion())
        self.assertEqual([a.args[0] for a in cc.call_args_list],
                         [("rustdesk.exemple.fr", 21116), ("rustdesk.exemple.fr", 21117)])

    def test_relais_muet(self):
        activer()
        def ouvrir(adresse, timeout):
            if adresse[1] == 21117:
                raise OSError("refusée")
            return mock.MagicMock()
        with mock.patch("integrations_rustdesk.connecteur.socket.create_connection", side_effect=ouvrir):
            ok, message = connecteur("rustdesk").tester_connexion()
        self.assertFalse(ok)
        self.assertIn("relais (hbbr) sur 21117", message)

    def test_serveur_muet(self):
        activer()
        from integrations.base import ErreurConnecteur
        with mock.patch("integrations_rustdesk.connecteur.socket.create_connection", side_effect=OSError("délai")):
            with self.assertRaises(ErreurConnecteur):
                connecteur("rustdesk").tester_connexion()


class PriseEnMainTests(TestCase):
    def setUp(self):
        activer()
        self.camille, self.pro, self.part, self.sophie, self.paul = donnees()
        self.client.force_login(self.camille)
        self.t = services.creer_ticket(sujet="Outlook plante", client=self.pro, demandeur=self.sophie,
                                       notifier=False)
        self.poste = Poste.objects.create(identifiant="123456789", nom="PC de Sophie", client=self.pro,
                                          contact=self.sophie)
        self.autre = Poste.objects.create(identifiant="987654321", nom="PC de l'accueil", client=self.pro)
        Poste.objects.create(identifiant="555666777", nom="PC de Paul", client=self.part, contact=self.paul)

    def test_panneau_sur_le_ticket(self):
        r = self.client.get(f"/support/{self.t.numero}/")
        self.assertContains(r, "Prise en main")
        self.assertContains(r, "PC de Sophie")
        self.assertContains(r, "123 456 789")
        self.assertContains(r, "PC de l&#x27;accueil")
        self.assertNotContains(r, "PC de Paul")
        # Le poste du demandeur vient en premier.
        contenu = r.content.decode()
        self.assertLess(contenu.index("PC de Sophie"), contenu.index("PC de l&#x27;accueil"))
        self.assertContains(r, 'name="chrono" value="1" checked')

    def test_panneau_absent_si_desactive(self):
        Integration.objects.filter(code="rustdesk").update(active=False)
        self.assertNotContains(self.client.get(f"/support/{self.t.numero}/"), "Prise en main")

    def test_panneau_absent_sans_module_support(self):
        u = User.objects.create_user("compta", password="x", is_staff=True)
        self.client.force_login(u)
        r = self.client.get(f"/support/{self.t.numero}/")
        self.assertNotContains(r, "/support/postes/ticket/", status_code=r.status_code)
        self.assertEqual(self.client.post(f"/support/postes/ticket/{self.t.numero}/",
                                          {"poste": self.poste.pk}).status_code, 403)
        self.assertFalse(self.t.messages.filter(texte__contains="Prise en main").exists())

    def test_prendre_la_main_sur_un_poste(self):
        r = self.client.post(f"/support/postes/ticket/{self.t.numero}/", {"poste": self.poste.pk, "chrono": "1"})
        self.assertRedirects(r, f"/support/{self.t.numero}/", fetch_redirect_response=False)
        note = self.t.messages.filter(type="systeme").last()
        self.assertIn("Prise en main à distance de « PC de Sophie » (ID 123 456 789)", note.texte)
        self.assertEqual(note.auteur, self.camille)
        self.poste.refresh_from_db()
        self.assertEqual(self.poste.derniere_prise_par, self.camille)
        self.assertTrue(chrono_services.chrono_de(self.camille, self.t).en_marche)
        # Au retour sur le ticket, la page ouvre RustDesk une fois.
        r = self.client.get(f"/support/{self.t.numero}/")
        self.assertContains(r, 'data-lien="rustdesk://connection/new/123456789"')
        self.assertContains(r, "RustDesk s'ouvre sur « PC de Sophie »")
        self.assertNotContains(self.client.get(f"/support/{self.t.numero}/"), "data-lien=")

    def test_sans_chrono(self):
        self.client.post(f"/support/postes/ticket/{self.t.numero}/", {"poste": self.poste.pk})
        self.assertIsNone(chrono_services.chrono_de(self.camille, self.t))

    def test_id_tape_et_garde(self):
        self.client.post(f"/support/postes/ticket/{self.t.numero}/",
                         {"poste": "", "identifiant": "111 222 333", "nom": "Portable", "enregistrer": "1"})
        p = Poste.objects.get(identifiant="111222333")
        self.assertEqual((p.client, p.contact, p.nom, p.ticket_origine), (self.pro, self.sophie, "Portable", self.t))
        self.assertIn("rustdesk://connection/new/111222333", self.client.get(f"/support/{self.t.numero}/").content.decode())

    def test_id_tape_sans_le_garder(self):
        self.client.post(f"/support/postes/ticket/{self.t.numero}/", {"poste": "", "identifiant": "111222333"})
        self.assertFalse(Poste.objects.filter(identifiant="111222333").exists())
        self.assertIn("l'ID 111 222 333", self.t.messages.filter(type="systeme").last().texte)

    def test_id_illisible(self):
        r = self.client.post(f"/support/postes/ticket/{self.t.numero}/",
                             {"poste": "", "identifiant": "abc"}, follow=True)
        self.assertContains(r, "Ce n&#x27;est pas un ID RustDesk")
        self.assertNotContains(r, "data-lien=")

    def test_poste_sans_client_suit_le_ticket(self):
        p = Poste.objects.create(identifiant="444555666", source="sans_compte", a_verifier=True, ticket_origine=self.t)
        self.assertContains(self.client.get(f"/support/{self.t.numero}/"), "À vérifier")
        self.client.post(f"/support/postes/ticket/{self.t.numero}/", {"poste": p.pk})
        p.refresh_from_db()
        self.assertEqual(p.client, self.pro)


class PostesTests(TestCase):
    def setUp(self):
        activer()
        self.camille, self.pro, self.part, self.sophie, self.paul = donnees()
        self.client.force_login(self.camille)

    def test_liste_et_formulaire(self):
        r = self.client.post("/support/postes/nouveau/", {"outil": "rustdesk", "identifiant": "123 456 789", "nom": "PC compta",
                                                                 "client": self.pro.pk, "contact": self.sophie.pk})
        self.assertRedirects(r, "/support/postes/", fetch_redirect_response=False)
        p = Poste.objects.get()
        self.assertEqual(p.identifiant, "123456789")
        r = self.client.get("/support/postes/?q=compta")
        self.assertContains(r, "PC compta")
        self.assertContains(r, "123 456 789")
        self.assertContains(self.client.get("/support/postes/?q=zzz"), "Aucun poste ne correspond")
        # Doublon refusé, contact d'un autre client refusé.
        r = self.client.post("/support/postes/nouveau/", {"outil": "rustdesk", "identifiant": "123456789", "client": self.pro.pk})
        self.assertContains(r, "déjà enregistré")
        r = self.client.post("/support/postes/nouveau/", {"outil": "rustdesk", "identifiant": "999888777", "client": self.pro.pk,
                                                                 "contact": self.paul.pk})
        self.assertEqual(r.status_code, 200)
        self.assertEqual(Poste.objects.count(), 1)
        self.assertEqual(self.client.get(f"/support/postes/{p.pk}/").status_code, 200)
        self.client.post(f"/support/postes/{p.pk}/supprimer/")
        self.assertFalse(Poste.objects.exists())

    def test_panneau_fiche_client(self):
        Poste.objects.create(identifiant="123456789", nom="PC de Sophie", client=self.pro, contact=self.sophie)
        r = self.client.get(f"/clients/{self.pro.pk}/")
        self.assertContains(r, "Prise en main")
        self.assertContains(r, "PC de Sophie")
        r = self.client.post("/support/postes/nouveau/", {
            "prefixe": "distance", "distance-client": self.pro.pk, "distance-outil": "rustdesk", "distance-identifiant": "222333444",
            "distance-nom": "Portable", "distance-contact": "", "suivant": f"/clients/{self.pro.pk}/"})
        self.assertRedirects(r, f"/clients/{self.pro.pk}/", fetch_redirect_response=False)
        self.assertEqual(Poste.objects.get(identifiant="222333444").client, self.pro)
        r = self.client.post("/support/postes/nouveau/", {
            "prefixe": "distance", "distance-client": self.pro.pk, "distance-outil": "rustdesk", "distance-identifiant": "x",
            "suivant": f"/clients/{self.pro.pk}/"}, follow=True)
        self.assertContains(r, "Poste non enregistré")

    def test_pages_fermees_si_desactive(self):
        Integration.objects.filter(code="rustdesk").update(active=False)
        u = User.objects.create_user("jp", password="x", is_staff=True)
        self.client.force_login(u)
        self.assertEqual(self.client.get("/support/postes/").status_code, 403)
        self.client.force_login(self.camille)
        self.assertEqual(self.client.get("/support/postes/").status_code, 404)


@override_settings(ALLOWED_HOSTS=["support.exemple.fr", "testserver"], STORAGES=STOCKAGE)
class PortailTests(TestCase):
    def setUp(self):
        cache.clear()
        activer(cle_publique="CLE-PUBLIQUE=", url_telechargement="https://rustdesk.com/fr/")
        self.camille, self.pro, self.part, self.sophie, self.paul = donnees()
        from clients.models import DomaineMail
        DomaineMail.objects.create(client=self.pro, domaine="duval.fr")

    def test_sans_connexion_poste_a_verifier(self):
        r = self.client.get("/demande-sans-compte/", **HOTE)
        self.assertContains(r, "Votre ID RustDesk")
        self.assertContains(r, "CLE-PUBLIQUE=")
        self.assertContains(r, "rustdesk.exemple.fr")
        with self.captureOnCommitCallbacks(execute=True):
            self.client.post("/demande-sans-compte/", incident(id_distance="123 456 789"), **HOTE)
        t = Ticket.objects.get()
        p = Poste.objects.get()
        self.assertEqual((p.identifiant, p.client, p.contact, p.source, p.a_verifier, p.ticket_origine),
                         ("123456789", self.pro, None, "sans_compte", True, t))
        self.assertTrue(t.messages.filter(texte__contains="ID RustDesk donné : 123 456 789").exists())

    def test_id_deja_connu_d_un_autre_client(self):
        Poste.objects.create(identifiant="123456789", nom="Caisse", client=self.part)
        with self.captureOnCommitCallbacks(execute=True):
            self.client.post("/demande-sans-compte/", incident(id_distance="123456789"), **HOTE)
        t = Ticket.objects.get()
        self.assertEqual(Poste.objects.count(), 1)
        self.assertEqual(Poste.objects.get().client, self.part)  # rien n'est déplacé
        self.assertTrue(t.messages.filter(texte__contains="d'un autre client").exists())

    def test_id_illisible_refuse(self):
        r = self.client.post("/demande-sans-compte/", incident(id_distance="mon mot de passe"), **HOTE)
        self.assertContains(r, "Ce n&#x27;est pas un ID RustDesk")
        self.assertFalse(Ticket.objects.exists())

    def test_champ_absent_si_desactive_ou_decoche(self):
        Integration.objects.filter(code="rustdesk").update(active=False)
        self.assertNotContains(self.client.get("/demande-sans-compte/", **HOTE), "ID RustDesk")
        activer(portail=False)
        self.assertNotContains(self.client.get("/demande-sans-compte/", **HOTE), "ID RustDesk")

    def test_portail_connecte(self):
        u = User.objects.create_user("ak-1", email="sophie@duval.fr")
        inviter(self.sophie)
        self.client.force_login(u)
        relier_contact(u)
        self.assertContains(self.client.get("/demande/", **HOTE), "Votre ID RustDesk")
        with self.captureOnCommitCallbacks(execute=True):
            self.client.post("/demande/", {"sujet": "Écran noir", "urgence": "2", "description": "Depuis ce matin.",
                                           "id_distance": "123456789"}, **HOTE)
        p = Poste.objects.get()
        self.assertEqual((p.client, p.contact, p.source, p.a_verifier), (self.pro, self.sophie, "portail", False))


class PlusieursLogicielsTests(TestCase):
    def setUp(self):
        activer()
        activer("teamviewer")
        activer("anydesk")
        self.camille, self.pro, self.part, self.sophie, self.paul = donnees()
        self.client.force_login(self.camille)
        self.t = services.creer_ticket(sujet="Outlook plante", client=self.pro, demandeur=self.sophie,
                                       notifier=False)

    def test_liens(self):
        self.assertEqual(connecteur("teamviewer").lien("123456789"), "teamviewer10://control?device=123456789")
        self.assertEqual(connecteur("anydesk").lien("exemple@ad"), "anydesk:exemple@ad")
        activer("anydesk", format_lien="https://exemple.fr/{id}")
        self.assertEqual(connecteur("anydesk").lien("123456789"), "anydesk:123456789")

    def test_un_seul_panneau_et_choix_du_logiciel(self):
        Poste.objects.create(outil="teamviewer", identifiant="123456789", nom="PC TV", client=self.pro)
        Poste.objects.create(outil="anydesk", identifiant="123456789", nom="PC AD", client=self.pro)
        r = self.client.get(f"/support/{self.t.numero}/")
        self.assertEqual(r.content.decode().count('id="prise-en-main"'), 1)
        self.assertContains(r, "TeamViewer · ")
        self.assertContains(r, '<option value="anydesk">AnyDesk</option>')
        self.assertEqual(self.client.get(f"/clients/{self.pro.pk}/").content.decode().count("distance-ajout\""), 1)

    def test_prendre_la_main_avec_le_logiciel_du_poste(self):
        p = Poste.objects.create(outil="teamviewer", identifiant="123456789", nom="PC TV", client=self.pro)
        self.client.post(f"/support/postes/ticket/{self.t.numero}/", {"poste": p.pk})
        self.assertIn("avec TeamViewer", self.t.messages.filter(type="systeme").last().texte)
        r = self.client.get(f"/support/{self.t.numero}/")
        self.assertContains(r, 'data-lien="teamviewer10://control?device=123456789"')
        self.assertContains(r, "TeamViewer s'ouvre")

    def test_id_tape_avec_anydesk(self):
        self.client.post(f"/support/postes/ticket/{self.t.numero}/",
                         {"poste": "", "outil": "anydesk", "identifiant": "accueil@ad", "enregistrer": "1"})
        p = Poste.objects.get()
        self.assertEqual((p.outil, p.identifiant, p.client), ("anydesk", "accueil@ad", self.pro))

    def test_logiciel_desactive_refuse(self):
        Integration.objects.filter(code="anydesk").update(active=False)
        p = Poste.objects.create(outil="anydesk", identifiant="123456789", client=self.pro)
        r = self.client.post(f"/support/postes/ticket/{self.t.numero}/", {"poste": p.pk}, follow=True)
        self.assertContains(r, "pas activé")
        self.assertNotContains(r, "PC AD")

    def test_sans_rustdesk_le_panneau_reste(self):
        Integration.objects.filter(code="rustdesk").update(active=False)
        r = self.client.get(f"/support/{self.t.numero}/")
        self.assertEqual(r.content.decode().count('id="prise-en-main"'), 1)

    @override_settings(ALLOWED_HOSTS=["support.exemple.fr", "testserver"], STORAGES=STOCKAGE)
    def test_portail_choix_du_logiciel(self):
        cache.clear()
        r = self.client.get("/demande-sans-compte/", **HOTE)
        self.assertContains(r, "Votre ID de prise en main")
        self.assertContains(r, "Télécharger TeamViewer")
        with self.captureOnCommitCallbacks(execute=True):
            self.client.post("/demande-sans-compte/", incident(id_distance="987 654 321", outil_distance="teamviewer"), **HOTE)
        p = Poste.objects.get()
        self.assertEqual((p.outil, p.identifiant, p.a_verifier), ("teamviewer", "987654321", True))
