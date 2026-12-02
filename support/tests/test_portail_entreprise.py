"""Portail client : cloisonnement par entreprise, rôles, demandes de changement, rendez-vous,
devis et factures."""
import hashlib
import hmac
import json
from datetime import date, timedelta
from decimal import Decimal
from unittest import mock

from django.contrib.auth.models import User
from django.test import TestCase, override_settings
from django.utils import timezone

from clients.models import Client, Contact
from commercial.models import Activite, Etape, LigneProposition, Opportunite, Proposition
from integrations_pennylane.models import Document
from support import authentik, services
from support.models import AccesPortail, InvitationPortail, ProfilAgent, Ticket
from support.oidc import relier_contact

from .outils import donnees

HOTE = {"HTTP_HOST": "support.exemple.fr"}
SECRET = "secret-de-test"


def inviter(contact, manager=False, compte=None):
    return InvitationPortail.objects.create(contact=contact, envoyee_le=timezone.now(), manager=manager,
                                            compte_authentik=compte)


def devis(client, statut=Proposition.Statut.ENVOYEE, objet="Renouvellement du parc"):
    o = Opportunite.objects.create(client=client, intitule=objet, etape=Etape.objects.first())
    p = Proposition.objects.create(opportunite=o, objet=objet, statut=statut)
    LigneProposition.objects.create(proposition=p, libelle="Poste de travail", quantite=1, prix_unitaire=900)
    return p


@override_settings(ALLOWED_HOSTS=["app.exemple.fr", "support.exemple.fr", "testserver"])
class LiaisonTests(TestCase):
    """Un compte n'est relié qu'au contact que l'équipe a invité, et seulement par le bon compte Authentik."""

    def setUp(self):
        self.camille, self.pro, self.part, self.sophie, self.paul = donnees()

    def test_adresse_seule_ne_suffit_pas(self):
        u = User.objects.create_user("ak-x", email="sophie@duval.fr")
        self.assertIsNone(relier_contact(u))
        inviter(self.sophie, manager=True)
        acces = relier_contact(u)
        self.assertEqual((acces.contact, acces.manager), (self.sophie, True))

    @override_settings(SUPPORT_AUTHENTIK_JETON="jeton")
    def test_compte_authentik_verifie(self):
        inviter(self.sophie, compte=42)
        faux = mock.Mock(return_value={"pk": 42, "uid": "hash-du-bon-compte", "uuid": "u-u-i-d"})
        with mock.patch.object(authentik, "_appel", faux):
            self.assertIsNone(relier_contact(User.objects.create_user("ak-autre", email="sophie@duval.fr")))
            acces = relier_contact(User.objects.create_user("ak-hash-du-bon-compte", email="sophie@duval.fr"))
        self.assertEqual(acces.contact, self.sophie)
        faux.assert_called_with("GET", "/core/users/42/")

    @override_settings(SUPPORT_AUTHENTIK_JETON="jeton")
    def test_authentik_injoignable_refuse(self):
        inviter(self.sophie, compte=42)
        with mock.patch.object(authentik, "_appel", side_effect=authentik.ErreurAuthentik("panne")):
            self.assertIsNone(relier_contact(User.objects.create_user("ak-1", email="sophie@duval.fr")))
        self.assertFalse(AccesPortail.objects.exists())


@override_settings(ALLOWED_HOSTS=["app.exemple.fr", "support.exemple.fr", "testserver"],
                   CALDIY_URL="https://cal.exemple.fr", CALDIY_TYPE_RDV_COMMERCIAL="camillemartin/rdv-commercial",
                   CALDIY_WEBHOOK_SECRET=SECRET, NEXTCLOUD_URL="")
class EntrepriseTests(TestCase):
    def setUp(self):
        self.camille, self.pro, self.part, self.sophie, self.paul = donnees()
        self.pro.code = "CU2612-0009"
        self.pro.save()
        # Un collègue de Sophie dans la même entreprise, et une autre entreprise.
        self.marc = Contact.objects.create(nom="Duval", prenom="Marc", email="marc@duval.fr")
        self.marc.clients.add(self.pro)
        self.autre = Client.objects.create(nom="Boulangerie Rival", statut="client")
        self.rival = Contact.objects.create(nom="Rival", prenom="Jean", email="jean@rival.fr")
        self.rival.clients.add(self.autre)
        self.t_sophie = services.creer_ticket(sujet="Imprimante de Sophie", client=self.pro, demandeur=self.sophie,
                                              notifier=False)
        self.t_marc = services.creer_ticket(sujet="Messagerie de Marc", client=self.pro, demandeur=self.marc,
                                            notifier=False)
        self.t_rival = services.creer_ticket(sujet="Caisse de la boulangerie", client=self.autre,
                                             demandeur=self.rival, notifier=False)
        self.u = User.objects.create_user("ak-1", email="sophie@duval.fr")
        inviter(self.sophie)
        self.client.force_login(self.u)
        self.acces = relier_contact(self.u)

    def passer_manager(self):
        self.acces.voit_tout_le_client = True
        self.acces.save()

    def get(self, url):
        return self.client.get(url, **HOTE)

    # --- Tickets ---------------------------------------------------------------

    def test_utilisateur_ne_voit_que_ses_demandes(self):
        r = self.get("/?filtre=toutes")
        self.assertContains(r, "Imprimante de Sophie")
        self.assertNotContains(r, "Messagerie de Marc")
        self.assertNotContains(r, "Caisse de la boulangerie")
        self.assertEqual(self.get(f"/tickets/{self.t_marc.numero}/").status_code, 404)
        self.assertEqual(self.get(f"/tickets/{self.t_rival.numero}/").status_code, 404)

    def test_manager_voit_ses_collegues_jamais_les_autres_entreprises(self):
        self.passer_manager()
        r = self.get("/?filtre=toutes")
        self.assertContains(r, "Messagerie de Marc")
        self.assertContains(r, "Marc Duval")
        self.assertNotContains(r, "Caisse de la boulangerie")
        self.assertEqual(self.get(f"/tickets/{self.t_marc.numero}/").status_code, 200)
        self.assertEqual(self.get(f"/tickets/{self.t_rival.numero}/").status_code, 404)

    def test_acces_coupe(self):
        self.acces.actif = False
        self.acces.save()
        r = self.get("/")
        self.assertEqual(r.status_code, 403)
        self.assertContains(r, "Accès suspendu", status_code=403)
        self.assertEqual(self.get(f"/tickets/{self.t_sophie.numero}/").status_code, 403)

    # --- Devis et factures -----------------------------------------------------

    def test_devis_et_factures_reserves_aux_managers(self):
        p = devis(self.pro)
        self.assertEqual(self.get("/devis-et-factures/").status_code, 404)
        self.assertEqual(self.get(f"/devis/{p.pk}/pdf/").status_code, 404)
        self.assertNotContains(self.get("/"), "Devis et factures")

    def test_manager_voit_les_documents_de_son_entreprise_seulement(self):
        self.passer_manager()
        mien = devis(self.pro, objet="Renouvellement du parc")
        devis(self.pro, statut=Proposition.Statut.BROUILLON, objet="Brouillon interne")
        rival = devis(self.autre, objet="Caisse enregistreuse")
        Document.objects.create(genre="facture", pennylane_id=1, client=self.pro, numero="F-2027-001",
                                libelle="Installation", montant_ttc=Decimal("1080"), statut="upcoming",
                                date=date(2027, 1, 5))
        facture_rival = Document.objects.create(genre="facture", pennylane_id=2, client=self.autre,
                                                numero="F-2027-002", statut="paid")
        Document.objects.create(genre="facture", pennylane_id=3, client=self.pro, numero="F-BROUILLON",
                                brouillon=True)
        r = self.get("/devis-et-factures/")
        self.assertContains(r, mien.numero)
        self.assertContains(r, "Renouvellement du parc")
        self.assertNotContains(r, "Brouillon interne")
        self.assertNotContains(r, "Caisse enregistreuse")
        self.assertContains(r, "F-2027-001")
        self.assertNotContains(r, "F-2027-002")
        self.assertNotContains(r, "F-BROUILLON")
        self.assertEqual(self.get(f"/devis/{rival.pk}/pdf/").status_code, 404)
        self.assertEqual(self.get(f"/factures/{facture_rival.pk}/pdf/").status_code, 404)
        with mock.patch("commercial.pdf.pdf_devis", return_value=b"%PDF-1.7"):
            r = self.get(f"/devis/{mien.pk}/pdf/")
        self.assertEqual((r.status_code, r["Content-Type"]), (200, "application/pdf"))

    # --- Demandes de changement ------------------------------------------------

    def test_arrivee_et_depart_reserves_aux_managers(self):
        self.assertNotContains(self.get("/nouvelle/"), "Arrivée d&#x27;un collaborateur")
        self.assertEqual(self.get("/nouvelle/arrivee/").status_code, 404)
        self.assertEqual(self.client.post("/nouvelle/depart/", {"personne": "Marc", "date": "2027-02-01",
                                                                "mails": "supprimer"}, **HOTE).status_code, 404)
        self.assertFalse(Ticket.objects.filter(type=Ticket.Type.CHANGEMENT).exists())

    def test_manager_demande_une_arrivee(self):
        self.passer_manager()
        self.assertContains(self.get("/nouvelle/"), "Arrivée d&#x27;un collaborateur")
        r = self.client.post("/nouvelle/arrivee/", {
            "prenom": "Léa", "nom": "Martin", "poste": "Comptable", "date": "2027-02-01",
            "materiel": ["ordinateur", "telephone"], "applications": "Logiciel de paie", "comme": "Marc"}, **HOTE)
        t = Ticket.objects.get(type=Ticket.Type.CHANGEMENT)
        self.assertRedirects(r, f"/tickets/{t.numero}/", fetch_redirect_response=False)
        self.assertEqual((t.client, t.demandeur, t.canal, t.etiquettes), (self.pro, self.sophie, "portail", "onboarding"))
        self.assertEqual(t.sujet, "Arrivée de Léa Martin le 01/02/2027")
        self.assertIn("Matériel à prévoir : Ordinateur, Téléphone", t.description)
        self.assertIn("Poste ou service : Comptable", t.description)

    def test_depart(self):
        self.passer_manager()
        self.client.post("/nouvelle/depart/", {"personne": "Marc Duval", "date": "2027-03-31", "mails": "transferer",
                                               "destinataire": "Sophie"}, **HOTE)
        t = Ticket.objects.get(type=Ticket.Type.CHANGEMENT)
        self.assertEqual((t.sujet, t.etiquettes), ("Départ de Marc Duval le 31/03/2027", "offboarding"))
        self.assertIn("Transférer les nouveaux mails à un collègue", t.description)

    def test_demande_d_application_pour_tous(self):
        r = self.client.post("/nouvelle/application/", {"application": "Adobe Acrobat", "motif": "Signer des PDF",
                                                        "licence": "on"}, **HOTE)
        t = Ticket.objects.get(type=Ticket.Type.CHANGEMENT)
        self.assertRedirects(r, f"/tickets/{t.numero}/", fetch_redirect_response=False)
        self.assertEqual(t.sujet, "Demande d'application : Adobe Acrobat")
        self.assertIn("Nous avons déjà une licence : oui", t.description)

    def test_demande_pour_une_autre_entreprise_refusee(self):
        self.sophie.clients.add(self.part)  # deux entreprises : le choix devient obligatoire
        r = self.client.post("/nouvelle/application/", {"client": self.autre.pk, "application": "X",
                                                        "motif": "Y"}, **HOTE)
        self.assertEqual(r.status_code, 200)
        self.assertFalse(Ticket.objects.filter(type=Ticket.Type.CHANGEMENT).exists())

    # --- Rendez-vous -----------------------------------------------------------

    def test_rendez_vous_commercial(self):
        r = self.get("/nouvelle/rendez-vous/")
        self.assertTrue(r["Location"].startswith("https://cal.exemple.fr/camillemartin/rdv-commercial?"))
        self.assertIn("email=sophie%40duval.fr", r["Location"])
        self.assertIn("metadata%5Bclient%5D=CU2612-0009", r["Location"])
        with self.settings(CALDIY_TYPE_RDV_COMMERCIAL=""):
            self.assertEqual(self.get("/nouvelle/rendez-vous/").status_code, 404)
            self.assertNotContains(self.get("/nouvelle/"), "Prendre rendez-vous")

    def test_creneau_de_support_dans_l_agenda_de_l_agent(self):
        url = f"/tickets/{self.t_sophie.numero}/rdv/?agent={self.camille.pk}"
        r = self.get(url)  # pas encore de page réglée : retour au ticket
        self.assertRedirects(r, f"/tickets/{self.t_sophie.numero}/", fetch_redirect_response=False)
        ProfilAgent.objects.create(utilisateur=self.camille, page_rdv_support="camillemartin/support-15min")
        r = self.get(url)
        self.assertTrue(r["Location"].startswith("https://cal.exemple.fr/camillemartin/support-15min?"))
        self.assertIn(f"metadata%5Bticket%5D={self.t_sophie.reference}", r["Location"])
        self.assertEqual(self.get(f"/tickets/{self.t_rival.numero}/rdv/?agent={self.camille.pk}").status_code, 404)

    def _webhook(self, evenement, metadata, uid="r-1"):
        debut = timezone.make_aware(timezone.datetime(2027, 2, 4, 10, 0))
        corps = json.dumps({"triggerEvent": evenement, "payload": {
            "uid": uid, "startTime": debut.isoformat(), "endTime": (debut + timedelta(minutes=15)).isoformat(),
            "attendees": [{"email": "sophie@duval.fr", "name": "Sophie Duval"}], "metadata": metadata}}).encode()
        signature = hmac.new(SECRET.encode(), corps, hashlib.sha256).hexdigest()
        return self.client.post("/commandes/caldiy/webhook/", corps, content_type="application/json",
                                headers={"X-Cal-Signature-256": signature})

    def test_webhook_rendez_vous_de_support(self):
        self.client.logout()
        meta = {"ticket": self.t_sophie.reference}
        self.assertEqual(self._webhook("BOOKING_CREATED", meta).json()["ticket"], self.t_sophie.reference)
        self._webhook("BOOKING_CREATED", meta)  # rejoué par cal.diy : pas de doublon
        evenements = self.t_sophie.messages.filter(type="systeme")
        self.assertEqual(evenements.count(), 1)
        self.assertIn("jeudi 4 février 2027 à 10:00 (15 min)", evenements.get().texte)
        self._webhook("BOOKING_CANCELLED", meta)
        self.assertTrue(self.t_sophie.messages.filter(texte__startswith="Rendez-vous de support annulé").exists())

    def test_webhook_rendez_vous_commercial(self):
        self.client.logout()
        meta = {"portail": "commercial", "client": "CU2612-0009"}
        self._webhook("BOOKING_CREATED", meta)
        a = Activite.objects.get(type="rdv")
        self.assertEqual((a.client, a.echeance, a.fait), (self.pro, date(2027, 2, 4), False))
        self._webhook("BOOKING_CANCELLED", meta)
        a.refresh_from_db()
        self.assertTrue(a.fait)

    def test_ancienne_marque_renommee_par_la_migration(self):
        """Les activités marquées avec l'adresse de l'ancien serveur cal.diy restent annulables."""
        from importlib import import_module

        from django.apps import apps
        migration = import_module("commercial.migrations.0007_marque_reservations_caldiy")
        a = Activite.objects.create(client=self.pro, type="rdv", echeance=date(2027, 2, 4),
                                    resultat="Réservation cal.exemple.fr r-1")
        migration.renommer(apps, None)
        a.refresh_from_db()
        self.assertEqual(a.resultat, "Réservation cal.diy r-1")
        self.client.logout()
        self._webhook("BOOKING_CANCELLED", {"portail": "commercial", "client": "CU2612-0009"})
        a.refresh_from_db()
        self.assertTrue(a.fait)


@override_settings(CALDIY_URL="https://cal.exemple.fr")
class EquipeTests(TestCase):
    def setUp(self):
        self.camille, self.pro, self.part, self.sophie, self.paul = donnees()
        self.client.force_login(self.camille)

    def test_bouton_creneau_dans_la_reponse(self):
        t = services.creer_ticket(sujet="Wi-Fi", client=self.pro, demandeur=self.sophie, notifier=False)
        self.assertContains(self.client.get(f"/support/{t.numero}/"), "Régler mon créneau de support")
        r = self.client.post("/support/mon-agenda/", {"page_rdv_support": "https://cal.exemple.fr/camillemartin/support-15min/",
                                                      "suivant": f"/support/{t.numero}/"})
        self.assertRedirects(r, f"/support/{t.numero}/", fetch_redirect_response=False)
        self.assertEqual(ProfilAgent.objects.get().page_rdv_support, "camillemartin/support-15min")
        r = self.client.get(f"/support/{t.numero}/")
        self.assertContains(r, "Proposer un créneau de 15 min")
        self.assertContains(r, f"https://support.exemple.fr/tickets/{t.numero}/rdv/?agent={self.camille.pk}")

    def test_adresse_invalide_refusee(self):
        r = self.client.post("/support/mon-agenda/", {"page_rdv_support": "javascript:alert(1)"})
        self.assertEqual(r.status_code, 200)
        self.assertFalse(ProfilAgent.objects.exists())

    def test_role_et_coupure_depuis_le_crm(self):
        inviter(self.sophie)
        acces = relier_contact(User.objects.create_user("ak-1", email="sophie@duval.fr"))
        url = f"/support/contacts/{self.sophie.pk}/portail/"
        self.client.post(url, {"action": "manager", "suivant": f"/clients/{self.pro.pk}/"})
        acces.refresh_from_db()
        self.assertTrue(acces.manager)
        self.assertTrue(InvitationPortail.objects.get().manager)
        self.client.post(url, {"action": "couper"})
        acces.refresh_from_db()
        self.assertFalse(acces.actif)
        onglet = self.client.get(f"/clients/{self.pro.pk}/contacts/")
        self.assertContains(onglet, "Accès coupé")
        self.assertContains(onglet, 'value="rouvrir"')
