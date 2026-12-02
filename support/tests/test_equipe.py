"""Assignation, intervenants, escalade au niveau 2 et rattachement des demandes de changement à un devis."""
from django.contrib.auth.models import User
from django.core import mail
from django.core.exceptions import ValidationError
from django.test import TestCase, override_settings

from commercial.models import Etape, Opportunite, Proposition
from clients.models import Client
from droits.models import GroupeAuthentik
from support import notifications, services
from support.models import Message, Niveau, ProfilAgent, Ticket

from .outils import donnees


def devis_pour(client, objet="Arrivée d'un salarié"):
    o = Opportunite.objects.create(client=client, intitule=objet,
                                   etape=Etape.objects.filter(nature="en_cours").first())
    return Proposition.objects.create(opportunite=o, objet=objet)


@override_settings(EMAIL_BACKEND="django.core.mail.backends.locmem.EmailBackend")
class EquipeTests(TestCase):
    def setUp(self):
        self.camille, self.pro, self.part, self.sophie, self.paul = donnees()
        self.lea = User.objects.create_user("lea", email="lea@exemple.fr", first_name="Léa", last_name="Morel",
                                            is_staff=True)
        self.expert = User.objects.create_user("expert", email="expert@exemple.fr", first_name="Marc",
                                               last_name="Expert", is_staff=True)
        GroupeAuthentik.objects.get(nom="IT").membres.add(self.lea, self.expert)
        ProfilAgent.objects.create(utilisateur=self.expert, niveau=Niveau.N2)
        self.t = services.creer_ticket(sujet="Serveur lent", client=self.pro, demandeur=self.sophie,
                                       assigne=self.lea, notifier=False)
        self.client.force_login(self.lea)

    # --- Plusieurs intervenants ------------------------------------------------
    def test_un_collegue_qui_repond_rejoint_le_ticket_et_signe(self):
        with self.captureOnCommitCallbacks(execute=True):
            services.repondre(self.t, texte="Je prends le relais sur ce point.", auteur=self.camille)
        self.t.refresh_from_db()
        self.assertEqual(self.t.assigne, self.lea)
        self.assertEqual(list(self.t.intervenants.all()), [self.camille])
        self.assertEqual(self.t.equipe(), [self.lea, self.camille])

    def test_signature_de_la_reponse_au_nom_de_l_agent(self):
        with self.captureOnCommitCallbacks(execute=True):
            services.repondre(self.t, texte="Redémarrez la box.", auteur=self.lea)
        corps = mail.outbox[-1].body
        self.assertIn("Redémarrez la box.\n\nLéa Morel\n\n--", corps)

    def test_message_du_client_previent_assigne_et_intervenants(self):
        self.t.intervenants.add(self.camille)
        with self.captureOnCommitCallbacks(execute=True):
            services.message_client(self.t, texte="Toujours lent", contact=self.sophie)
        self.assertEqual(sorted(mail.outbox[-1].to), ["camille@exemple.fr", "lea@exemple.fr"])
        self.assertIn(f"/support/{self.t.numero}/", mail.outbox[-1].body)

    def test_panneau_equipe_ajouter_retirer_assigner(self):
        url = f"/support/{self.t.numero}/equipe/"
        self.client.post(url, {"intervenant": self.camille.pk})
        self.assertEqual(list(self.t.intervenants.all()), [self.camille])
        self.client.post(url, {"retirer": self.camille.pk})
        self.assertFalse(self.t.intervenants.exists())
        self.client.post(url, {"action": "assigner", "assigne": self.camille.pk})
        self.t.refresh_from_db()
        self.assertEqual(self.t.assigne, self.camille)
        self.assertEqual(list(self.t.intervenants.all()), [self.lea])  # l'ancienne assignée reste au courant
        self.assertTrue(self.t.messages.filter(type="systeme", texte__startswith="Assigné à camille").exists())

    def test_vues_les_miens_niveau2_et_filtre_par_agent(self):
        self.t.intervenants.add(self.camille)
        autre = services.creer_ticket(sujet="Souris cassée", client=self.part, notifier=False)
        self.client.force_login(self.camille)
        page = self.client.get("/support/?vue=miens").content.decode()
        self.assertIn("Serveur lent", page)
        self.assertNotIn("Souris cassée", page)
        page = self.client.get(f"/support/?vue=tous&agent={self.lea.pk}").content.decode()
        self.assertIn("Serveur lent", page)
        self.assertNotIn("Souris cassée", page)
        self.assertIn("Souris cassée", self.client.get("/support/?vue=tous&agent=aucun").content.decode())
        services.escalader(autre, vers=self.expert, motif="Pilote introuvable", auteur=self.camille)
        page = self.client.get("/support/?vue=niveau2").content.decode()
        self.assertIn("Souris cassée", page)
        self.assertNotIn("Serveur lent", page)

    # --- Escalade ----------------------------------------------------------------
    def test_escalade_au_niveau_2(self):
        r = self.client.get(f"/support/{self.t.numero}/")
        self.assertContains(r, "Escalader au niveau 2")
        self.assertContains(r, "Marc Expert · niveau 2")
        with self.captureOnCommitCallbacks(execute=True):
            self.client.post(f"/support/{self.t.numero}/escalader/",
                             {"vers": self.expert.pk, "motif": "Disque en erreur SMART, hors de mon périmètre"})
        self.t.refresh_from_db()
        self.assertEqual((self.t.niveau, self.t.assigne), (Niveau.N2, self.expert))
        self.assertIsNotNone(self.t.escalade_le)
        self.assertEqual(list(self.t.intervenants.all()), [self.lea])
        note = self.t.messages.get(type=Message.Type.NOTE, texte__startswith="Escalade")
        self.assertIn("Disque en erreur SMART", note.texte)
        alerte = mail.outbox[-1]
        self.assertEqual(alerte.to, ["expert@exemple.fr"])
        self.assertIn("escaladé au niveau 2", alerte.subject)
        self.assertIn("Léa Morel vous a transmis", alerte.body)
        # Le client ne voit rien de l'escalade.
        self.assertFalse(self.t.messages.filter(type__in=("reponse",)).exists())
        r = self.client.get(f"/support/{self.t.numero}/")
        self.assertContains(r, "Rendre au niveau 1")

    def test_escalade_sans_motif_refusee(self):
        self.client.post(f"/support/{self.t.numero}/escalader/", {"vers": self.expert.pk, "motif": ""})
        self.t.refresh_from_db()
        self.assertEqual(self.t.niveau, Niveau.N1)

    def test_retour_au_niveau_1(self):
        services.escalader(self.t, vers=self.expert, motif="x", auteur=self.lea)
        self.client.post(f"/support/{self.t.numero}/niveau-1/", {"vers": self.lea.pk})
        self.t.refresh_from_db()
        self.assertEqual((self.t.niveau, self.t.assigne), (Niveau.N1, self.lea))
        self.assertEqual(list(self.t.intervenants.all()), [self.expert])

    def test_profil_support_regle_le_niveau(self):
        self.client.post("/support/mon-agenda/", {"page_rdv_support": "", "niveau": 2})
        self.assertEqual(ProfilAgent.objects.get(utilisateur=self.lea).niveau, Niveau.N2)

    # --- Demande de changement ↔ devis ------------------------------------------
    def test_devis_reserve_aux_demandes_de_changement_du_meme_client(self):
        devis = devis_pour(self.pro)
        self.t.devis = devis
        with self.assertRaises(ValidationError):
            self.t.full_clean()
        self.t.type = Ticket.Type.CHANGEMENT
        self.t.full_clean()
        self.t.devis = devis_pour(Client.objects.create(nom="Autre", statut="client"))
        with self.assertRaises(ValidationError):
            self.t.full_clean()

    def test_rattacher_un_devis_depuis_la_fiche(self):
        devis = devis_pour(self.pro)
        url = f"/support/{self.t.numero}/proprietes/"
        # Un incident n'a pas de champ devis : rien n'est rattaché.
        self.assertNotContains(self.client.get(f"/support/{self.t.numero}/"), 'name="devis"')
        self.client.post(url, {"statut": "ouvert", "priorite": 2, "type": "changement"})
        self.assertContains(self.client.get(f"/support/{self.t.numero}/"), 'name="devis"')
        self.client.post(url, {"statut": "ouvert", "priorite": 2, "type": "changement", "devis": devis.pk})
        self.t.refresh_from_db()
        self.assertEqual(self.t.devis, devis)
        self.assertContains(self.client.get(f"/support/{self.t.numero}/"), devis.numero)
        self.assertEqual(list(devis.tickets.all()), [self.t])

    def test_proprietes_ne_desassignent_plus(self):
        self.client.post(f"/support/{self.t.numero}/proprietes/", {"statut": "ouvert", "priorite": 2,
                                                                   "type": "incident"})
        self.t.refresh_from_db()
        self.assertEqual(self.t.assigne, self.lea)

    def test_nouveau_ticket_avec_intervenants_et_devis(self):
        devis = devis_pour(self.pro)
        self.client.post("/support/nouveau/", {
            "client": self.pro.pk, "sujet": "Arrivée de Paul", "canal": "portail", "type": "changement",
            "priorite": 2, "statut": "nouveau", "assigne": self.lea.pk, "intervenants": [self.lea.pk, self.camille.pk],
            "devis": devis.pk})
        t = Ticket.objects.get(sujet="Arrivée de Paul")
        self.assertEqual((t.devis, t.assigne), (devis, self.lea))
        self.assertEqual(list(t.intervenants.all()), [self.camille])

    def test_sans_equipe_on_previent_l_adresse_du_support(self):
        t = services.creer_ticket(sujet="x", client=self.pro, notifier=False)
        with self.settings(SUPPORT_NOTIFIER=["support@exemple.fr"]):
            self.assertEqual(notifications._equipe(t), ["support@exemple.fr"])


@override_settings(EMAIL_BACKEND="django.core.mail.backends.locmem.EmailBackend")
class SuiteCommercialeTests(TestCase):
    """Demande de changement hors contrat → affaire chez le commercial du client, ticket fermé."""
    def setUp(self):
        self.camille, self.pro, self.part, self.sophie, self.paul = donnees()
        self.vendeur = User.objects.create_user("paul", email="paul@exemple.fr", first_name="Paul",
                                                last_name="Vendeur", is_staff=True)
        GroupeAuthentik.objects.get_or_create(nom="Sales")[0].membres.add(self.vendeur)
        self.pro.responsable = self.vendeur
        self.pro.save()
        self.t = services.creer_ticket(sujet="Nouveau poste pour l'accueil", description="Un iMac si possible.",
                                       client=self.pro, demandeur=self.sophie, type=Ticket.Type.CHANGEMENT,
                                       assigne=self.camille, notifier=False)
        self.client.force_login(self.camille)

    def test_passer_au_commercial_du_client_ferme_le_ticket(self):
        page = self.client.get(f"/support/{self.t.numero}/")
        self.assertContains(page, "Passer au commercial")
        self.assertContains(page, "Paul Vendeur</b>, commercial du client")
        with self.captureOnCommitCallbacks(execute=True):
            self.client.post(f"/support/{self.t.numero}/commercial/", {"note": "Budget 1 500 €"})
        self.t.refresh_from_db()
        o = self.t.affaire
        self.assertEqual((o.client, o.contact, o.responsable, o.intitule),
                         (self.pro, self.sophie, self.vendeur, "Nouveau poste pour l'accueil"))
        self.assertEqual(o.etape.nature, "en_cours")
        self.assertIn(self.t.reference, o.notes)
        self.assertIn("Budget 1 500 €", o.notes)
        self.assertTrue(o.activites.filter(responsable=self.vendeur, fait=False).exists())
        # Le ticket est fermé, le client prévenu par une réponse, le commercial par mail.
        self.assertEqual(self.t.statut, Ticket.Statut.FERME)
        reponse = self.t.messages.get(type=Message.Type.REPONSE)
        self.assertIn("transmise à Paul Vendeur", reponse.texte)
        destinataires = {tuple(m.to): m for m in mail.outbox}
        self.assertIn("transmise à Paul Vendeur", destinataires[("sophie@duval.fr",)].body)
        self.assertIn(f"/affaires/{o.pk}/", destinataires[("paul@exemple.fr",)].body)
        self.assertFalse(any("résolue" in m.subject.lower() for m in mail.outbox))
        # La fiche ticket garde le lien ; la fiche affaire cite le ticket.
        page = self.client.get(f"/support/{self.t.numero}/")
        self.assertContains(page, "Suite commerciale")
        self.assertContains(page, f"/affaires/{o.pk}/")
        self.client.force_login(self.vendeur)  # Sales : ouvre le pipeline, pas le support
        page = self.client.get(f"/affaires/{o.pk}/")
        self.assertContains(page, self.t.reference)
        self.assertNotContains(page, f'href="/support/{self.t.numero}/"')

    def test_client_sans_commercial_affaire_a_affecter_sur_sa_fiche(self):
        self.pro.responsable = None
        self.pro.save()
        self.assertContains(self.client.get(f"/support/{self.t.numero}/"), "la fiche client n'en a pas")
        with self.captureOnCommitCallbacks(execute=True):
            self.client.post(f"/support/{self.t.numero}/commercial/", {})
        self.t.refresh_from_db()
        o = self.t.affaire
        self.assertIsNone(o.responsable)
        self.assertIn("notre service commercial", self.t.messages.get(type=Message.Type.REPONSE).texte)
        self.client.force_login(self.vendeur)
        page = self.client.get(f"/affaires/{o.pk}/").content.decode()
        self.assertIn("Personne ne suit cette affaire", page)
        choix = page.split('name="responsable"')[1].split("</select>")[0]
        self.assertIn("Paul Vendeur", choix)
        technicien = User.objects.create_user("tech", first_name="Tech", last_name="Nicien", is_staff=True)
        self.assertNotIn("Tech Nicien", choix)
        self.client.post(f"/affaires/{o.pk}/commercial/", {"responsable": technicien.pk})
        o.refresh_from_db()
        self.assertIsNone(o.responsable)
        self.client.post(f"/affaires/{o.pk}/commercial/", {"responsable": self.vendeur.pk})
        o.refresh_from_db()
        self.assertEqual(o.responsable, self.vendeur)
        self.assertEqual(o.activites.get().responsable, self.vendeur)

    def test_fiche_client_propose_les_commerciaux(self):
        self.client.force_login(self.vendeur)
        page = self.client.get(f"/clients/{self.pro.pk}/modifier/").content.decode()
        self.assertIn("Commercial", page)
        choix = page.split('name="responsable"')[1].split("</select>")[0]
        self.assertIn("Paul Vendeur", choix)

    def test_ni_incident_ni_ticket_sans_client(self):
        self.t.type = Ticket.Type.INCIDENT
        self.t.save()
        self.assertNotContains(self.client.get(f"/support/{self.t.numero}/"), "Suite commerciale")
        self.client.post(f"/support/{self.t.numero}/commercial/", {})
        sans_client = services.creer_ticket(sujet="x", type=Ticket.Type.CHANGEMENT, notifier=False)
        self.assertContains(self.client.get(f"/support/{sans_client.numero}/"), "Choisissez d'abord le client")
        self.client.post(f"/support/{sans_client.numero}/commercial/", {})
        self.assertFalse(Opportunite.objects.exists())
        self.t.refresh_from_db()
        self.assertEqual(self.t.statut, Ticket.Statut.NOUVEAU)

    def test_demande_rattachee_a_un_contrat_passe_au_commercial_sur_demande(self):
        from datetime import date

        from clients.models import Contrat
        contrat = Contrat.objects.create(client=self.pro, type=Contrat.Type.MAINTENANCE, intitule="Maintenance",
                                         debut=date(2026, 1, 1))
        t = services.creer_ticket(sujet="Nouveau switch", client=self.pro, demandeur=self.sophie,
                                  type=Ticket.Type.CHANGEMENT, notifier=False)
        self.assertEqual(t.contrat, contrat)  # contrat de support choisi d'office
        self.assertContains(self.client.get(f"/support/{t.numero}/"), "Rattachée au contrat « Maintenance »")
        self.client.post(f"/support/{t.numero}/commercial/", {})
        t.refresh_from_db()
        self.assertIsNotNone(t.affaire)
        self.assertEqual(t.statut, Ticket.Statut.FERME)
