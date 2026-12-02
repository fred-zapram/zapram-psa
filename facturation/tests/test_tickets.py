"""Facturation des tickets : rattachement à un contrat, ou cumul mensuel des tickets « facturables »."""
from datetime import date
from decimal import Decimal

from django.contrib.auth.models import User
from django.core.exceptions import ValidationError
from django.test import TestCase

from catalogue.models import Article
from clients.models import Contrat, creer_grille_exemple
from droits.models import GroupeAuthentik
from integrations_pennylane import services as pl
from integrations_pennylane.tests.test_pennylane import Base as BasePennylane
from support.models import SaisieTemps, Ticket
from support.tests.outils import donnees

from facturation import services
from facturation import tickets as cumul
from facturation.models import Facture

from .test_facturation import FauxPennylaneFactures

JANVIER = date(2027, 1, 31)
DISTANCE, SUR_PLACE = SaisieTemps.Mode.DISTANCE, SaisieTemps.Mode.SUR_PLACE


def tarifs(distance="60", sur_place="80"):
    creer_grille_exemple()
    Article.objects.filter(reference="SUPPORT-DISTANCE").update(prix_vente_ht=Decimal(distance))
    Article.objects.filter(reference="SUPPORT-SUR-PLACE").update(prix_vente_ht=Decimal(sur_place))


def temps(ticket, minutes, jour=12, mode=DISTANCE, **champs):
    return SaisieTemps.objects.create(ticket=ticket, date=date(2027, 1, jour), duree_reelle_min=minutes, mode=mode,
                                      **champs)


class Regles(TestCase):
    def setUp(self):
        self.camille, self.pro, self.part, *_ = donnees()
        tarifs()

    def ticket(self, client=None, **champs):
        return Ticket.objects.create(sujet="Imprimante muette", client=client or self.pro, **champs)

    def test_articles_du_tarif_crees_par_la_migration(self):
        self.assertEqual(Article.objects.get(reference="SUPPORT-DISTANCE").unite, "heure")
        self.assertTrue(Article.objects.filter(reference="SUPPORT-SUR-PLACE").exists())

    def test_sans_contrat_le_temps_va_au_cumul_mensuel(self):
        t = self.ticket()
        self.assertEqual((t.contrat, t.facturable, t.mode_facturation), (None, True, "mensuel"))
        temps(t, 50, jour=5)   # 1 h
        temps(t, 10, jour=20)  # 15 min
        temps(t, 30, jour=21, mode=SUR_PLACE)  # 1 h minimum sur place
        f = cumul.preparer_facture(self.pro, JANVIER, self.camille)
        self.assertEqual((f.genre, f.echeancier, f.client), (Facture.Genre.TICKETS, None, self.pro))
        self.assertEqual((f.periode_debut, f.periode_fin), (date(2027, 1, 1), JANVIER))
        self.assertTrue(f.reference.endswith("-T202701"))
        lignes = list(f.lignes.all())
        self.assertEqual([(l.quantite, l.prix_unitaire) for l in lignes],
                         [(Decimal("1.25"), Decimal("60.00")), (Decimal("1.00"), Decimal("80.00"))])
        self.assertIn(t.reference, lignes[0].libelle)
        self.assertIn("05/01, 20/01", lignes[0].libelle)
        self.assertEqual(f.total_ht, Decimal("155.00"))
        self.assertIn("quart d'heure", f.mentions)
        self.assertEqual(f.echeance, f.date + (date(2027, 2, 1) - date(2027, 1, 2)))
        self.assertEqual(t.saisies_temps.filter(facture=f).count(), 3)
        with self.assertRaisesMessage(ValidationError, "Rien à facturer"):
            cumul.preparer_facture(self.pro, JANVIER)

    def test_case_decochee_rien_n_est_facture(self):
        t = self.ticket(facturable=False)
        self.assertEqual(t.mode_facturation, "non_facture")
        s = temps(t, 45, mode=SUR_PLACE)
        self.assertEqual(s.etat_facturation[0], "non_facture")
        self.assertEqual(cumul.resume_du_mois(JANVIER), [])

    def test_mois_suivant_et_oublis_des_mois_d_avant(self):
        t = self.ticket()
        temps(t, 30, jour=10)
        fevrier = SaisieTemps.objects.create(ticket=t, date=date(2027, 2, 3), duree_reelle_min=30)
        self.assertEqual(cumul.saisies_a_facturer(JANVIER), [t.saisies_temps.get(date__month=1)])
        resume = cumul.resume_du_mois(date(2027, 2, 28))
        self.assertEqual(resume[0]["anciennes"], 1)
        f = cumul.preparer_facture(self.pro, date(2027, 2, 28))
        self.assertIn("antérieures", f.mentions)
        fevrier.refresh_from_db()
        self.assertEqual(fevrier.facture, f)

    def test_forfait_d_heures_decompte_puis_depassement_au_mois(self):
        forfait = Contrat.objects.create(client=self.part, type=Contrat.Type.HEURES, debut=date(2026, 12, 1),
                                         heures_incluses=1)
        t = self.ticket(client=self.part)
        self.assertEqual((t.contrat, t.mode_facturation), (forfait, "forfait"))
        temps(t, 45, jour=4)
        franchit = temps(t, 30, jour=6)  # 15 min sur le forfait, 15 min de dépassement
        self.assertEqual((franchit.forfait, franchit.hors_forfait_min), (forfait, 15))
        self.assertIn("dépassement à facturer", franchit.etat_facturation[1])
        hors = temps(t, 30, jour=8)  # forfait épuisé
        self.assertEqual(hors.forfait, None)
        self.assertEqual(hors.etat_facturation[1], "à facturer")
        f = cumul.preparer_facture(self.part, JANVIER)
        ligne = f.lignes.get()
        self.assertEqual((ligne.quantite, ligne.prix_unitaire), (Decimal("0.75"), Decimal("60.00")))
        self.assertIn("06/01, 08/01", ligne.libelle)
        self.assertIn("hors forfait", ligne.libelle)
        self.assertIn("Forfait d'heures en cours : 0 min restantes", f.mentions)

    def test_depassement_non_facture_si_case_decochee(self):
        Contrat.objects.create(client=self.part, type=Contrat.Type.HEURES, debut=date(2026, 12, 1),
                               heures_incluses=Decimal("0.25"))
        t = self.ticket(client=self.part, facturable=False)
        temps(t, 15)
        temps(t, 30)
        self.assertEqual(cumul.resume_du_mois(JANVIER), [])

    def test_changer_de_contrat_recalcule_le_depassement(self):
        petit = Contrat.objects.create(client=self.pro, type=Contrat.Type.HEURES, debut=date(2026, 12, 1),
                                       heures_incluses=Decimal("0.5"))
        t = self.ticket()
        s = temps(t, 60)
        self.assertEqual((s.forfait, s.hors_forfait_min), (petit, 30))
        grand = Contrat.objects.create(client=self.pro, type=Contrat.Type.HEURES, debut=date(2026, 12, 1),
                                       heures_incluses=5, intitule="Forfait 5 h")
        t.contrat = grand
        t.save()
        s.refresh_from_db()
        self.assertEqual((s.forfait, s.hors_forfait_min), (grand, 0))
        from support.models import solde_forfait_minutes
        self.assertEqual((solde_forfait_minutes(petit), solde_forfait_minutes(grand)), (30, 240))

    def test_maintenance_temps_inclus_deplacement_facture_au_particulier_en_ht(self):
        contrat = Contrat.objects.create(client=self.part, type=Contrat.Type.MAINTENANCE, debut=date(2026, 1, 1))
        t = self.ticket(client=self.part, site=self.part.sites.get())
        self.assertEqual((t.contrat, t.mode_facturation), (contrat, "contrat"))
        s = temps(t, 90, mode=SUR_PLACE)
        self.assertEqual(s.frais_deplacement, Decimal("39.00"))  # 30 € + 30 % montagne, TTC (particulier)
        f = cumul.preparer_facture(self.part, JANVIER)
        ligne = f.lignes.get()
        self.assertIn("Déplacement du 12/01/2027", ligne.libelle)
        self.assertEqual(ligne.prix_unitaire, Decimal("32.50"))  # 39 TTC → 32,50 HT
        self.assertEqual(f.total_ttc, Decimal("39.00"))

    def test_regie_au_taux_du_contrat(self):
        Contrat.objects.create(client=self.pro, type=Contrat.Type.REGIE, debut=date(2026, 1, 1),
                               taux_horaire_ht=Decimal("72"))
        t = self.ticket()
        self.assertEqual(t.mode_facturation, "mensuel")
        temps(t, 120)
        self.assertEqual(cumul.preparer_facture(self.pro, JANVIER).total_ht, Decimal("144.00"))

    def test_tarif_manquant_bloque_la_preparation(self):
        Article.objects.filter(reference__startswith="SUPPORT-").update(prix_vente_ht=None)
        temps(self.ticket(), 30)
        resume = cumul.resume_du_mois(JANVIER)
        self.assertIn("SUPPORT-DISTANCE", resume[0]["problemes"][0])
        with self.assertRaisesMessage(ValidationError, "Tarif horaire manquant"):
            cumul.preparer_facture(self.pro, JANVIER)
        factures, erreurs = cumul.preparer_tout(JANVIER)
        self.assertEqual((factures, len(erreurs)), ([], 1))

    def test_contrat_change_le_temps_non_facture_suit(self):
        forfait = Contrat.objects.create(client=self.pro, type=Contrat.Type.HEURES, debut=date(2026, 12, 1),
                                         heures_incluses=10)
        t = self.ticket()
        s = temps(t, 60)
        self.assertEqual(s.forfait, forfait)
        t.contrat = None
        t.facturable = True
        t.save()
        # Sans contrat, le forfait en cours du client reste décompté…
        s.refresh_from_db()
        self.assertEqual(s.forfait, forfait)
        # … sauf si le ticket n'est pas facturé.
        t.facturable = False
        t.save()
        s.refresh_from_db()
        self.assertIsNone(s.forfait)
        self.assertEqual(cumul.resume_du_mois(JANVIER), [])

    def test_contrat_d_un_autre_client_retire(self):
        autre = Contrat.objects.create(client=self.part, type=Contrat.Type.MAINTENANCE, debut=date(2026, 1, 1))
        t = self.ticket(contrat=autre)
        self.assertIsNone(t.contrat)

    def test_abandon_et_avoir_remettent_le_temps_a_facturer(self):
        t = self.ticket()
        temps(t, 60)
        f = cumul.preparer_facture(self.pro, JANVIER)
        services.annuler(f)
        self.assertEqual(len(cumul.saisies_a_facturer(JANVIER)), 1)
        f2 = cumul.preparer_facture(self.pro, JANVIER)
        self.assertTrue(f2.reference.endswith("-T202701-2"))
        Facture.objects.filter(pk=f2.pk).update(statut=Facture.Statut.EMISE, numero="F-2027-010")
        f2.refresh_from_db()
        avoir = services.preparer_avoir(f2)
        self.assertEqual(avoir.reference, f"{f2.reference}-AV1")
        self.assertTrue(avoir.est_interventions)
        self.assertIsNone(avoir.proposition)
        self.assertEqual(len(cumul.saisies_a_facturer(JANVIER)), 1)

    def test_lire_mois(self):
        self.assertEqual(cumul.lire_mois("2027-02"), (date(2027, 2, 1), date(2027, 2, 28)))
        self.assertEqual(cumul.mois_precedent(date(2027, 3, 4)), (date(2027, 2, 1), date(2027, 2, 28)))
        self.assertEqual(cumul.lire_mois("n'importe quoi", (1, 2)), (1, 2))


class Emission(BasePennylane):
    def setUp(self):
        super().setUp()
        self.faux.__class__ = FauxPennylaneFactures
        tarifs()

    def test_facture_d_interventions_part_chez_pennylane(self):
        t = Ticket.objects.create(sujet="Messagerie", client=self.pro)
        temps(t, 60)
        f = cumul.preparer_facture(self.pro, JANVIER)
        pl.emettre_facture(self.c.api(), f, finaliser=True)
        f.refresh_from_db()
        self.assertEqual(f.statut, Facture.Statut.EMISE)
        corps = [a for a in self.faux.appels if a[0] == "POST" and a[1] == "customer_invoices"][0][3]
        self.assertEqual(corps["invoice_lines"][0]["unit"], "heure")
        self.assertEqual(corps["external_reference"], f.reference)
        from envois.services import message_facture
        objet, texte = message_facture(f)
        self.assertIn("interventions de janvier 2027", texte)


class Ecrans(TestCase):
    def setUp(self):
        self.camille, self.pro, self.part, *_ = donnees()
        GroupeAuthentik.objects.get_or_create(nom="Sales")[0].membres.add(self.camille)
        self.client.force_login(self.camille)
        tarifs()
        self.contrat = Contrat.objects.create(client=self.pro, type=Contrat.Type.REGIE, debut=date(2026, 1, 1),
                                              intitule="Régie 2027")
        self.t = Ticket.objects.create(sujet="Serveur lent", client=self.pro)
        temps(self.t, 60)

    def test_ecran_du_mois_puis_preparation(self):
        r = self.client.get("/facturation/tickets/?mois=2027-01")
        self.assertContains(r, "Tickets à facturer")
        self.assertContains(r, self.pro.nom)
        self.assertContains(r, "60,00")
        self.assertContains(self.client.get("/facturation/"), "Tickets de")
        r = self.client.post("/facturation/tickets/preparer/", {"mois": "2027-01", "client": self.pro.pk})
        f = Facture.objects.get(genre=Facture.Genre.TICKETS)
        self.assertRedirects(r, f"/facturation/factures/{f.pk}/")
        r = self.client.get(f"/facturation/factures/{f.pk}/")
        self.assertContains(r, "Temps repris")
        self.assertContains(r, self.t.reference)
        self.assertContains(self.client.get("/facturation/?vue=a_emettre"), f.reference)

    def test_tout_preparer(self):
        r = self.client.post("/facturation/tickets/preparer/", {"mois": "2027-01"})
        self.assertRedirects(r, "/facturation/tickets/?mois=2027-01")
        self.assertEqual(Facture.objects.filter(genre=Facture.Genre.TICKETS).count(), 1)

    def test_fiche_ticket_et_proprietes(self):
        r = self.client.get(f"/support/{self.t.numero}/")
        self.assertContains(r, "Régie")  # rattaché d'office au contrat de régie en cours
        self.assertContains(r, "à facturer")
        r = self.client.post(f"/support/{self.t.numero}/proprietes/", {
            "statut": self.t.statut, "priorite": self.t.priorite, "type": self.t.type, "contrat": "",
            "facturable": ""})
        self.t.refresh_from_db()
        self.assertEqual((self.t.contrat, self.t.facturable), (None, False))
        self.assertTrue(self.t.messages.filter(texte__contains="facturation").exists())
        self.assertContains(self.client.get(f"/support/{self.t.numero}/"), "non facturé")

    def test_contrat_d_un_autre_client_refuse_dans_les_proprietes(self):
        autre = Contrat.objects.create(client=self.part, type=Contrat.Type.MAINTENANCE, debut=date(2026, 1, 1))
        self.client.post(f"/support/{self.t.numero}/proprietes/", {
            "statut": self.t.statut, "priorite": self.t.priorite, "type": self.t.type, "contrat": autre.pk,
            "facturable": "on"})
        self.t.refresh_from_db()
        self.assertEqual(self.t.contrat, self.contrat)


class Droits(TestCase):
    def test_ecran_reserve_au_commerce(self):
        it = User.objects.create_user("jp", password="x")
        GroupeAuthentik.objects.get_or_create(nom="IT")[0].membres.add(it)
        self.client.force_login(it)
        self.assertNotEqual(self.client.get("/facturation/tickets/").status_code, 200)
