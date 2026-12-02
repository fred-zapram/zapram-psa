"""Portail sans connexion : incident déposé avec son adresse mail, création de compte en autonomie,
domaines mail des clients, tableau de bord, urgence « panne générale »."""
import re
import time
from unittest import mock

from django.contrib.auth.models import User
from django.core import mail, signing
from django.core.cache import cache
from django.test import TestCase, override_settings

from clients.models import Client, Contact, DomaineMail, Note
from espace.forms import ClientForm
from support import authentik
from support.models import AccesPortail, InvitationPortail, Ticket
from support.oidc import relier_contact

from .outils import donnees
from .test_invitation import FauxAuthentik

HOTE = {"HTTP_HOST": "support.exemple.fr"}
STOCKAGE = {"default": {"BACKEND": "django.core.files.storage.InMemoryStorage"},
            "staticfiles": {"BACKEND": "django.contrib.staticfiles.storage.StaticFilesStorage"}}


def jeton(age=10):
    return signing.Signer(salt="portail-public").sign(str(int(time.time() - age)))


def incident(**champs):
    return {"email": "sophie@duval.fr", "nom": "Sophie Duval", "telephone": "", "entreprise": "",
            "sujet": "L'imprimante ne répond plus", "urgence": "2", "description": "Depuis ce matin.",
            "site_internet": "", "jeton": jeton(), **champs}


@override_settings(ALLOWED_HOSTS=["support.exemple.fr", "testserver"], STORAGES=STOCKAGE)
class DemandeSansCompteTests(TestCase):
    def setUp(self):
        cache.clear()
        self.camille, self.pro, self.part, self.sophie, self.paul = donnees()
        DomaineMail.objects.create(client=self.pro, domaine="duval.fr")

    def envoyer(self, **champs):
        with self.captureOnCommitCallbacks(execute=True):
            return self.client.post("/demande-sans-compte/", incident(**champs), **HOTE)

    def test_page_ouverte_sans_connexion(self):
        r = self.client.get("/connexion/", **HOTE)
        self.assertContains(r, "/demande-sans-compte/")
        r = self.client.get("/demande-sans-compte/", **HOTE)
        self.assertContains(r, "Signaler un incident")
        self.assertContains(r, "Panne générale")

    def test_contact_connu(self):
        r = self.envoyer()
        t = Ticket.objects.get()
        self.assertRedirects(r, "/demande-sans-compte/envoyee/", fetch_redirect_response=False)
        self.assertEqual((t.client, t.demandeur, t.canal, t.type), (self.pro, self.sophie, "portail", "incident"))
        self.assertIn("sans-connexion", t.liste_etiquettes)
        self.assertIn("contact Sophie Duval", t.messages.filter(type="systeme").get().texte)
        accuse = mail.outbox[0]
        self.assertEqual(accuse.to, ["sophie@duval.fr"])
        self.assertIn("/inscription/", accuse.body)
        r = self.client.get("/demande-sans-compte/envoyee/", **HOTE)
        self.assertContains(r, t.reference)

    def test_reconnu_par_le_domaine(self):
        self.envoyer(email="Marc@Duval.fr", nom="Marc Perrin", telephone="06 12 34 56 78")
        t = Ticket.objects.get()
        self.assertEqual((t.client, t.demandeur, t.demandeur_email), (self.pro, None, "marc@duval.fr"))
        self.assertIn("06 12 34 56 78", t.description)
        self.assertIn(self.pro.code_client, t.messages.filter(type="systeme").get().texte)

    def test_inconnu_a_qualifier(self):
        self.envoyer(email="quelquun@gmail.com", entreprise="Boulangerie Petit")
        t = Ticket.objects.get()
        self.assertIsNone(t.client)
        self.assertIn("Boulangerie Petit", t.description)

    def test_panne_generale(self):
        self.envoyer(urgence="4")
        t = Ticket.objects.get()
        self.assertEqual(t.priorite, 4)
        self.assertEqual(t.liste_etiquettes, ["sans-connexion", "panne-generale"])

    def test_pot_de_miel(self):
        r = self.envoyer(site_internet="http://spam.example")
        self.assertEqual(r.status_code, 200)
        self.assertFalse(Ticket.objects.exists())

    def test_trop_rapide_ou_jeton_falsifie(self):
        self.envoyer(jeton=jeton(age=0))
        self.envoyer(jeton="123:faux")
        self.envoyer(jeton=jeton(age=7 * 3600))
        self.assertFalse(Ticket.objects.exists())

    def test_limite_par_adresse(self):
        for _ in range(4):
            r = self.envoyer()
        self.assertEqual(Ticket.objects.count(), 3)
        self.assertContains(r, "plusieurs demandes")

    def test_limite_par_ip(self):
        for i in range(8):
            self.envoyer(email=f"personne{i}@duval.fr")
        self.assertEqual(Ticket.objects.count(), 6)

    def test_trop_de_fichiers(self):
        from django.core.files.uploadedfile import SimpleUploadedFile
        fichiers = [SimpleUploadedFile(f"c{i}.png", b"x", "image/png") for i in range(4)]
        r = self.client.post("/demande-sans-compte/", {**incident(), "fichiers": fichiers}, **HOTE)
        self.assertContains(r, "3 fichiers au plus")
        self.assertFalse(Ticket.objects.exists())

    def test_rien_du_ticket_n_est_visible_sans_compte(self):
        self.envoyer()
        t = Ticket.objects.get()
        r = self.client.get(f"/tickets/{t.numero}/", **HOTE)
        self.assertEqual(r.status_code, 302)


@override_settings(ALLOWED_HOSTS=["support.exemple.fr", "testserver"], STORAGES=STOCKAGE)
class PanneGeneraleConnecteTests(TestCase):
    def test_portail_connecte(self):
        _, pro, _, sophie, _ = donnees()
        u = User.objects.create_user("ak-s", email="sophie@duval.fr")
        AccesPortail.objects.create(utilisateur=u, contact=sophie)
        self.client.force_login(u)
        r = self.client.get("/demande/", **HOTE)
        self.assertContains(r, "Signaler un incident")
        self.client.post("/demande/", {"sujet": "Plus d'internet", "urgence": "4", "description": "Tout le bureau",
                                       "client": pro.pk}, **HOTE)
        t = Ticket.objects.get()
        self.assertEqual((t.priorite, t.type, t.etiquettes), (4, "incident", "panne-generale"))


@override_settings(ALLOWED_HOSTS=["support.exemple.fr", "testserver"], SUPPORT_AUTHENTIK_JETON="jeton",
                   SUPPORT_OIDC_ACTIVE=True, STORAGES=STOCKAGE)
class InscriptionTests(TestCase):
    def setUp(self):
        cache.clear()
        self.camille, self.pro, self.part, self.sophie, self.paul = donnees()
        self.domaine = DomaineMail.objects.create(client=self.pro, domaine="duval.fr")

    def demander(self, email, prenom="Marc", nom="Perrin"):
        return self.client.post("/inscription/", {"email": email, "prenom": prenom, "nom": nom,
                                                  "site_internet": "", "jeton": jeton()}, **HOTE)

    def lien(self):
        return re.search(r"https?://\S+/inscription/(\S+)/", mail.outbox[-1].body).group(1)

    def test_domaine_du_client(self):
        r = self.demander("marc@duval.fr")
        self.assertRedirects(r, "/inscription/envoyee/", fetch_redirect_response=False)
        self.assertEqual(mail.outbox[0].to, ["marc@duval.fr"])
        jeton_lien = self.lien()
        faux = FauxAuthentik()
        with mock.patch.object(authentik, "_appel", faux):
            # L'ouverture du lien (ou un antivirus qui le visite) ne crée rien.
            r = self.client.get(f"/inscription/{jeton_lien}/", **HOTE)
            self.assertContains(r, "Créer mon compte")
            self.assertFalse(Contact.objects.filter(email="marc@duval.fr").exists())
            r = self.client.post(f"/inscription/{jeton_lien}/", **HOTE)
        self.assertEqual(r.status_code, 302)
        self.assertIn("flow_token=abc", r["Location"])
        marc = Contact.objects.get(email="marc@duval.fr")
        self.assertEqual((marc.prenom, marc.nom, list(marc.clients.all())), ("Marc", "Perrin", [self.pro]))
        invitation = InvitationPortail.objects.get(contact=marc)
        self.assertFalse(invitation.manager)
        compte = faux.comptes[0]
        self.assertEqual(compte["type"], "external")
        self.assertIn(compte["pk"], faux.membres)
        self.assertIn(compte["pk"], faux.groupe(f"Client - {self.pro.code_client}")["users"])
        self.assertTrue(Note.objects.filter(client=self.pro, texte__contains="marc@duval.fr").exists())
        # Première connexion : le compte est relié au nouveau contact, en simple utilisateur.
        with mock.patch.object(authentik, "_appel", faux):
            acces = relier_contact(User.objects.create_user(f"ak-{compte['pk']}", email="marc@duval.fr"))
        self.assertEqual((acces.contact, acces.manager), (marc, False))

    def test_contact_connu_meme_sur_messagerie_grand_public(self):
        self.paul.email = "paul.martin@gmail.com"
        self.paul.save()
        self.demander("paul.martin@gmail.com", "Paul", "Martin")
        with mock.patch.object(authentik, "_appel", FauxAuthentik()):
            r = self.client.post(f"/inscription/{self.lien()}/", **HOTE)
        self.assertEqual(r.status_code, 302)
        self.assertEqual(Contact.objects.filter(email__iexact="paul.martin@gmail.com").count(), 1)
        self.assertEqual(InvitationPortail.objects.get().contact, self.paul)

    def test_adresse_inconnue(self):
        r = self.demander("inconnu@ailleurs.fr")
        self.assertRedirects(r, "/inscription/envoyee/", fetch_redirect_response=False)
        self.assertNotIn("/inscription/", mail.outbox[0].body.split("demande-sans-compte")[0])
        self.assertIn("ne la reconnaissons pas", mail.outbox[0].body)

    def test_domaine_sans_inscription_libre(self):
        self.domaine.inscription = False
        self.domaine.save()
        self.demander("marc@duval.fr")
        self.assertIn("ne la reconnaissons pas", mail.outbox[0].body)

    def test_acces_coupe(self):
        u = User.objects.create_user("ak-s", email="sophie@duval.fr")
        AccesPortail.objects.create(utilisateur=u, contact=self.sophie, actif=False)
        self.demander("sophie@duval.fr", "Sophie", "Duval")
        self.assertIn("ne la reconnaissons pas", mail.outbox[0].body)

    def test_lien_falsifie_ou_expire(self):
        r = self.client.get("/inscription/faux:jeton/", **HOTE)
        self.assertContains(r, "expiré", status_code=400)
        vieux = signing.dumps({"e": "marc@duval.fr", "p": "M", "n": "P"}, salt="portail-inscription")
        with mock.patch("django.core.signing.time.time", return_value=time.time() + 25 * 3600):
            r = self.client.get(f"/inscription/{vieux}/", **HOTE)
        self.assertEqual(r.status_code, 400)

    @override_settings(SUPPORT_AUTHENTIK_JETON="")
    def test_fermee_sans_jeton(self):
        r = self.client.get("/inscription/", **HOTE)
        self.assertContains(r, "pas encore ouverte")
        self.demander("marc@duval.fr")
        self.assertEqual(mail.outbox, [])


@override_settings(ALLOWED_HOSTS=["support.exemple.fr", "testserver"])
class DomainesMailTests(TestCase):
    def setUp(self):
        self.camille, self.pro, self.part, self.sophie, self.paul = donnees()

    def formulaire(self, client, domaines):
        donnees_form = {"categorie": "pme", "statut": "client", "nom": client.nom, "code": client.code,
                        "domaines": domaines}
        return ClientForm(donnees_form, instance=client)

    def test_enregistre_et_normalise(self):
        f = self.formulaire(self.pro, "https://www.Duval.fr/, @menuiserie-duval.com duval.fr")
        self.assertTrue(f.is_valid(), f.errors)
        f.save()
        self.assertEqual(sorted(self.pro.domaines_mail.values_list("domaine", flat=True)),
                         ["duval.fr", "menuiserie-duval.com"])
        f = self.formulaire(self.pro, "duval.fr")
        self.assertTrue(f.is_valid())
        f.save()
        self.assertEqual(list(self.pro.domaines_mail.values_list("domaine", flat=True)), ["duval.fr"])

    def test_refus(self):
        DomaineMail.objects.create(client=self.part, domaine="martin.fr")
        f = self.formulaire(self.pro, "gmail.com, martin.fr, pas un domaine, exemple.fr")
        self.assertFalse(f.is_valid())
        texte = " ".join(f.errors["domaines"])
        self.assertIn("grand public", texte)
        self.assertIn(self.part.code_client, texte)
        self.assertIn("n'est pas un nom de domaine", texte)
        self.assertIn("domaine de Exemple", texte)

    def test_client_pour(self):
        DomaineMail.objects.create(client=self.pro, domaine="duval.fr")
        self.assertEqual(DomaineMail.client_pour("Marc@DUVAL.fr"), self.pro)
        self.assertIsNone(DomaineMail.client_pour("marc@gmail.com"))
        self.assertIsNone(DomaineMail.client_pour("pas-une-adresse"))


@override_settings(ALLOWED_HOSTS=["support.exemple.fr", "testserver"])
class TableauDeBordTests(TestCase):
    def setUp(self):
        _, self.pro, _, self.sophie, _ = donnees()
        self.u = User.objects.create_user("ak-s", email="sophie@duval.fr")

    def test_tuiles_utilisateur(self):
        AccesPortail.objects.create(utilisateur=self.u, contact=self.sophie)
        self.client.force_login(self.u)
        r = self.client.get("/", **HOTE)
        self.assertContains(r, 'class="tuile tuile--principale"')
        self.assertContains(r, "Signaler un incident")
        self.assertContains(r, "Autre demande")
        self.assertNotContains(r, "Signaler un problème")
        self.assertNotContains(r, "Devis et factures</b>")

    def test_tuiles_manager(self):
        AccesPortail.objects.create(utilisateur=self.u, contact=self.sophie, voit_tout_le_client=True)
        self.client.force_login(self.u)
        r = self.client.get("/", **HOTE)
        self.assertContains(r, "<b>Devis et factures</b>", html=False)
