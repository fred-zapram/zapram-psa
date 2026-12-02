"""Envoi des devis et factures par e-mail depuis la boîte commerciale."""
from unittest import mock

from django.contrib.auth.models import User
from django.core import mail
from django.test import TestCase, override_settings
from django.urls import reverse

from clients.models import Client, Contact, Note
from commercial.models import Proposition
from droits.models import GroupeAuthentik
from facturation.models import Facture
from facturation.tests.test_facturation import FauxPennylaneFactures, devis
from integrations_pennylane import services as pl
from integrations_pennylane.tests.test_pennylane import Base as BasePennylane

from envois import services
from envois.models import Envoi

PDF = b"%PDF-1.7 facture Pennylane"


def equipe(test):
    camille = User.objects.create_user("camille", password="x", is_staff=True, first_name="Camille",
                                    last_name="Martin", email="commercial@exemple.fr")
    GroupeAuthentik.objects.get_or_create(nom="Sales")[0].membres.add(camille)
    test.client.force_login(camille)
    return camille


@override_settings(ENVOIS_EMAIL="commercial@exemple.fr", ENVOIS_NOM="")
class Devis(TestCase):
    def setUp(self):
        self.camille = equipe(self)
        self.pro = Client.objects.create(nom="Menuiserie Duval", statut="client", email="compta@duval.fr")
        self.prop = devis(self.pro, statut=Proposition.Statut.BROUILLON)
        self.contact = Contact.objects.create(prenom="Julie", nom="Duval", email="julie@duval.fr")
        self.prop.opportunite.contact = self.contact
        self.prop.opportunite.save()
        self.url = reverse("devis_envoyer", args=[self.prop.pk])

    def test_formulaire_prerempli(self):
        page = self.client.get(self.url)
        self.assertContains(page, "julie@duval.fr")
        self.assertContains(page, "Bonjour Julie,")
        self.assertContains(page, f"Devis {self.prop.numero}")
        self.assertContains(page, "commercial@exemple.fr")

    def test_envoi_pdf_joint_et_devis_envoye(self):
        reponse = self.client.post(self.url, {"a": "julie@duval.fr, Paul <paul@duval.fr>", "copie": "",
                                              "objet": "Votre devis", "message": "Bonjour Julie", "annexes": ""})
        self.assertRedirects(reponse, reverse("proposition", args=[self.prop.pk]))
        self.assertEqual(len(mail.outbox), 1)
        m = mail.outbox[0]
        self.assertEqual(m.from_email, "Camille Martin · Exemple <commercial@exemple.fr>")
        self.assertEqual(m.to, ["julie@duval.fr", "paul@duval.fr"])
        self.assertEqual(m.reply_to, ["commercial@exemple.fr"])
        nom, contenu, type_mime = m.attachments[0]
        self.assertEqual((nom, type_mime), (f"Devis {self.prop.numero} v1.pdf", "application/pdf"))
        self.assertTrue(contenu.startswith(b"%PDF"))
        self.prop.refresh_from_db()
        self.assertEqual(self.prop.statut, Proposition.Statut.ENVOYEE)
        trace = Envoi.objects.get()
        self.assertEqual((trace.statut, trace.proposition, trace.client), (Envoi.Statut.ENVOYE, self.prop, self.pro))
        self.assertEqual(trace.pieces[0]["nom"], f"Devis {self.prop.numero} v1.pdf")
        self.assertTrue(Note.objects.filter(client=self.pro, type="mail", texte__contains=self.prop.numero).exists())
        fiche = self.client.get(reverse("proposition", args=[self.prop.pk]))
        self.assertContains(fiche, "Envois par e-mail")
        self.assertContains(fiche, "Renvoyer par e-mail")

    def test_adresse_illisible(self):
        reponse = self.client.post(self.url, {"a": "pas-une-adresse", "objet": "x", "message": "y"})
        self.assertContains(reponse, "Adresse illisible")
        self.assertEqual(len(mail.outbox), 0)

    def test_echec_smtp_garde_la_trace_et_le_brouillon(self):
        with mock.patch("django.core.mail.backends.locmem.EmailBackend.send_messages",
                        side_effect=OSError("Connexion refusée")):
            reponse = self.client.post(self.url, {"a": "julie@duval.fr", "objet": "x", "message": "y"})
        self.assertContains(reponse, "Connexion refusée")
        self.prop.refresh_from_db()
        self.assertEqual(self.prop.statut, Proposition.Statut.BROUILLON)
        self.assertEqual(Envoi.objects.get().statut, Envoi.Statut.ECHEC)

    def test_annexes_ajoutees(self):
        with mock.patch("commercial.pdf.annexes", return_value=[("Proposition commerciale", b"%PDF-annexe")]):
            self.client.post(self.url, {"a": "julie@duval.fr", "objet": "x", "message": "y", "annexes": "on"})
        noms = [a[0] for a in mail.outbox[0].attachments]
        self.assertEqual(noms[1], "Proposition commerciale.pdf")

    def test_module_commercial_requis(self):
        autre = User.objects.create_user("tech", password="x", is_staff=True)
        GroupeAuthentik.objects.get_or_create(nom="IT")[0].membres.add(autre)
        self.client.force_login(autre)
        self.assertEqual(self.client.get(self.url).status_code, 403)


@override_settings(ENVOIS_SMTP_MOT_DE_PASSE="secret-test", ENVOIS_SMTP_UTILISATEUR="commercial@exemple.fr",
                   EMAIL_BACKEND="django.core.mail.backends.smtp.EmailBackend", ENVOIS_IMAP_ENVOYES="Sent")
class Reglages(TestCase):
    def test_compte_dedie_et_copie_dans_envoyes(self):
        pro = Client.objects.create(nom="Duval", statut="client")
        with mock.patch("django.core.mail.backends.smtp.EmailBackend.send_messages", return_value=1) as envoi, \
                mock.patch("envois.services.imaplib.IMAP4_SSL") as imap:
            imap.return_value.__enter__.return_value.append.return_value = ("OK", [b""])
            trace = services.envoyer(genre="devis", client=pro, a="x@duval.fr", objet="o", corps="c", pieces=[])
        connexion = envoi.call_args[0][0][0].connection
        self.assertEqual((connexion.username, connexion.password), ("commercial@exemple.fr", "secret-test"))
        session = imap.return_value.__enter__.return_value
        session.login.assert_called_once_with("commercial@exemple.fr", "secret-test")
        self.assertEqual(session.append.call_args[0][0], "Sent")
        self.assertTrue(trace.copie_envoyes)
        self.assertNotIn("secret-test", str(Envoi.objects.values().get()))

    @override_settings(ENVOIS_SMTP_MOT_DE_PASSE="", EMAIL_HOST_PASSWORD="", EMAIL_HOST_USER="crm@exemple.fr")
    def test_alerte_sans_mot_de_passe(self):
        self.assertIn("Aucun mot de passe", services.etat_reglage()["alerte"])

    @override_settings(ENVOIS_SMTP_MOT_DE_PASSE="", EMAIL_HOST_PASSWORD="x", EMAIL_HOST_USER="crm@exemple.fr")
    def test_alerte_autre_compte(self):
        self.assertIn("adresse d'envoi", services.etat_reglage()["alerte"])


class Factures(BasePennylane):
    def setUp(self):
        super().setUp()
        self.faux.__class__ = FauxPennylaneFactures
        self.camille = equipe(self)
        self.prop = devis(self.pro)
        self.acompte = self.prop.echeancier.acomptes.get()
        self.url = reverse("facture_envoyer", args=[self.acompte.pk])

    def test_facture_non_emise_refusee(self):
        reponse = self.client.get(self.url)
        self.assertRedirects(reponse, reverse("facture", args=[self.acompte.pk]), fetch_redirect_response=False)
        self.assertNotContains(self.client.get(reverse("facture", args=[self.acompte.pk])), "Envoyer au client")

    def test_facture_emise_envoyee_avec_le_pdf_pennylane(self):
        pl.emettre_facture(self.c.api(), self.acompte, finaliser=True)
        self.acompte.refresh_from_db()
        fiche = self.client.get(reverse("facture", args=[self.acompte.pk]))
        self.assertContains(fiche, "Envoyer au client")
        page = self.client.get(self.url)
        self.assertContains(page, f"Facture n° {self.acompte.numero}")
        self.assertContains(page, "compta@duval.fr")  # pas de contact : e-mail du client
        with mock.patch("envois.services._telecharger", return_value=PDF) as telecharger:
            reponse = self.client.post(self.url, {"a": "compta@duval.fr", "objet": "Facture", "message": "Bonjour"})
        self.assertRedirects(reponse, reverse("facture", args=[self.acompte.pk]), fetch_redirect_response=False)
        telecharger.assert_called_once_with("https://app.pennylane.com/public/invoice/pdf?x=2")
        self.assertEqual(mail.outbox[-1].attachments[0], (f"Facture {self.acompte.numero}.pdf", PDF,
                                                          "application/pdf"))
        self.assertEqual(Envoi.objects.get().facture, self.acompte)
        self.assertEqual(self.acompte.statut, Facture.Statut.EMISE)

    def test_pdf_invalide(self):
        pl.emettre_facture(self.c.api(), self.acompte, finaliser=True)
        with mock.patch("envois.services._telecharger", return_value=b"<html>"):
            reponse = self.client.post(self.url, {"a": "compta@duval.fr", "objet": "Facture", "message": "Bonjour"})
        self.assertContains(reponse, "pas renvoyé un PDF")
        self.assertEqual(len(mail.outbox), 0)
