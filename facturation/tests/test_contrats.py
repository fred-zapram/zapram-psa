"""Contrats récurrents (option contrats_recurrents) et contrôle du parc (option controle_parc)."""
from datetime import date, timedelta
from decimal import Decimal

from django.contrib.auth.models import User
from django.core.exceptions import ValidationError
from django.test import TestCase, override_settings
from django.utils import timezone

from clients.models import Client, Contact, Contrat
from commandes.models import BonCommande, LigneBonCommande
from droits.models import GroupeAuthentik
from integrations.execution import lancer
from integrations_pennylane.tests.test_pennylane import Base as BasePennylane
from parc.models import Appareil, Perimetre, UtilisateurCouvert
from support.models import SaisieTemps, Ticket, arrondir_duree

from facturation import contrats as recurrents
from facturation import services
from facturation.models import ConditionsContrat, Facture, LigneContrat

from .test_facturation import FauxPennylaneFactures, devis

TOUTES = frozenset({"contrats_recurrents", "controle_parc"})
CONTRATS = frozenset({"contrats_recurrents"})
P = ConditionsContrat.Periodicite


def contrat(client, debut=date(2027, 1, 1), fin=None, type=Contrat.Type.MAINTENANCE, **conditions):
    c = Contrat.objects.create(client=client, type=type, intitule="Infogérance", debut=debut, fin=fin)
    cond = ConditionsContrat.objects.create(contrat=c, **conditions)
    return c, cond


def ligne(cond, libelle="Supervision poste", quantite=3, prix="20", **champs):
    return LigneContrat.objects.create(conditions=cond, libelle=libelle, quantite=quantite,
                                       prix_mensuel=Decimal(prix), **champs)


@override_settings(PSA_OPTIONS=TOUTES)
class Periodes(TestCase):
    def setUp(self):
        self.pro = Client.objects.create(nom="Menuiserie Duval", statut="client")

    def test_mensuelle_a_echoir_et_echu(self):
        _, cond = contrat(self.pro)
        self.assertEqual([p[:2] for p in cond.periodes(date(2027, 2, 15))],
                         [(date(2027, 1, 1), date(2027, 1, 31)), (date(2027, 2, 1), date(2027, 2, 28))])
        cond.terme = ConditionsContrat.Terme.ECHU
        self.assertEqual(len(cond.periodes(date(2027, 2, 15))), 1)

    def test_trimestrielle_semestrielle_annuelle(self):
        for periodicite, attendu in ((P.TRIMESTRIELLE, date(2027, 3, 31)), (P.SEMESTRIELLE, date(2027, 6, 30)),
                                     (P.ANNUELLE, date(2027, 12, 31))):
            _, cond = contrat(self.pro, periodicite=periodicite)
            periodes = cond.periodes(date(2027, 1, 1))
            self.assertEqual(periodes, [(date(2027, 1, 1), attendu, Decimal("1"))])

    def test_fin_du_contrat_au_prorata(self):
        _, cond = contrat(self.pro, fin=date(2027, 2, 14), periodicite=P.TRIMESTRIELLE)
        periodes = cond.periodes(date(2027, 12, 31))
        self.assertEqual(len(periodes), 1)
        debut, fin, fraction = periodes[0]
        self.assertEqual((debut, fin), (date(2027, 1, 1), date(2027, 2, 14)))
        self.assertEqual(fraction, Decimal(45) / Decimal(90))
        cond.prorata = False
        self.assertEqual(cond.periodes(date(2027, 12, 31))[0][2], Decimal("1"))

    def test_engagement_sans_reconduction_arrete_la_facturation(self):
        _, cond = contrat(self.pro, engagement_mois=12, reconduction_tacite=False)
        self.assertEqual(cond.fin_facturation, date(2027, 12, 31))
        self.assertEqual(len(cond.periodes(date(2029, 1, 1))), 12)

    def test_engagement_reconduit_et_preavis(self):
        _, cond = contrat(self.pro, engagement_mois=12, preavis_mois=3)
        self.assertEqual(cond.echeance_engagement(date(2027, 6, 1)), date(2027, 12, 31))
        self.assertEqual(cond.echeance_engagement(date(2028, 2, 1)), date(2028, 12, 31))
        self.assertEqual(cond.date_limite_resiliation(date(2027, 6, 1)), date(2027, 10, 1))
        self.assertIsNone(cond.fin_facturation)
        self.assertEqual(len(cond.periodes(date(2029, 1, 1))), 25)

    def test_sans_engagement_ni_facturation(self):
        _, cond = contrat(self.pro, facturer=False)
        self.assertEqual(cond.periodes(date(2028, 1, 1)), [])


@override_settings(PSA_OPTIONS=TOUTES)
class Echeances(TestCase):
    def setUp(self):
        self.pro = Client.objects.create(nom="Menuiserie Duval", statut="client", code_client="CU2701-0001")
        self.c, self.cond = contrat(self.pro, periodicite=P.TRIMESTRIELLE, engagement_mois=12)
        ligne(self.cond)
        ligne(self.cond, "Licence sauvegarde", 2, "5.50")

    def test_echeance_trimestrielle_facture_trois_mois(self):
        f = recurrents.preparer_echeance(self.cond, date(2027, 1, 1), date(2027, 3, 31))
        self.assertEqual((f.genre, f.contrat, f.client), (Facture.Genre.CONTRAT, self.c, self.pro))
        self.assertEqual(f.reference, f"CU2701-0001-CT{self.c.pk}-20270101")
        self.assertEqual([l.prix_unitaire for l in f.lignes.all()], [Decimal("60.00"), Decimal("16.50")])
        self.assertEqual(f.total_ht, Decimal("213.00"))  # 3 × 60 + 2 × 16,50
        self.assertIn("(3 mois) : du 01/01/2027 au 31/03/2027", f.lignes.first().libelle)
        self.assertIn("Engagement de 12 mois, échéance le 31/12/2027", f.mentions)
        with self.assertRaises(ValidationError):
            recurrents.preparer_echeance(self.cond, date(2027, 1, 1), date(2027, 3, 31))

    def test_generer_sans_doublon_et_avoir(self):
        creees, alertes = recurrents.generer_echeances(date(2027, 4, 2))
        self.assertEqual((len(creees), alertes), (2, []))
        self.assertEqual(recurrents.generer_echeances(date(2027, 4, 2)), ([], []))
        f = creees[0]
        f.statut, f.numero = Facture.Statut.EMISE, "F-2027-001"
        f.save()
        avoir = services.preparer_avoir(f)
        self.assertEqual((avoir.contrat, avoir.total_ht), (self.c, -f.total_ht))

    def test_prorata_de_la_derniere_periode(self):
        self.c.fin = date(2027, 2, 14)
        self.c.save()
        (debut, fin, fraction), = self.cond.periodes(date(2027, 6, 1))
        f = recurrents.preparer_echeance(self.cond, debut, fin, fraction)
        self.assertEqual(f.lignes.first().prix_unitaire, Decimal("30.00"))
        self.assertIn("prorata 50 %", f.lignes.first().libelle)

    def test_echeance_du_paiement_selon_le_contrat(self):
        self.cond.delai_paiement = 45
        self.cond.save()
        f = recurrents.preparer_echeance(self.cond, date(2027, 1, 1), date(2027, 3, 31))
        self.assertEqual(f.echeance, f.date + timedelta(days=45))

    @override_settings(PSA_OPTIONS=frozenset())
    def test_option_desactivee_rien_n_est_genere(self):
        self.assertEqual(recurrents.generer_echeances(date(2027, 4, 2)), ([], []))
        self.assertEqual(recurrents.a_echeance(), [])


@override_settings(PSA_OPTIONS=TOUTES)
class ControleParc(TestCase):
    def setUp(self):
        self.pro = Client.objects.create(nom="Menuiserie Duval", statut="client")
        self.c, self.cond = contrat(self.pro, controle_parc=True)
        Perimetre.objects.create(contrat=self.c)
        self.postes = ligne(self.cond, "Supervision poste", 2, compteur=LigneContrat.Compteur.ORDINATEURS)
        self.utilisateurs = ligne(self.cond, "Licence utilisateur", 1, "8", compteur=LigneContrat.Compteur.UTILISATEURS)
        for i in range(3):
            Appareil.objects.create(client=self.pro, nom=f"Mac {i}", numero_serie=f"C0{i}", contrat=self.c)
        Appareil.objects.create(client=self.pro, nom="iPhone", type="mobile", numero_serie="M01", contrat=self.c)
        Appareil.objects.create(client=self.pro, nom="Ancien", numero_serie="R01", contrat=self.c,
                                retire_le=timezone.now())
        sophie = Contact.objects.create(nom="Duval", prenom="Sophie", email="sophie@duval.fr")
        UtilisateurCouvert.objects.create(contrat=self.c, contact=sophie)

    def test_quantites_du_parc(self):
        q = recurrents.quantites_parc(self.c)
        self.assertEqual((q["ordinateur"], q["mobile"], q["appareils"], q["utilisateurs"]), (3, 1, 4, 1))

    def test_ecart_bloque_l_echeance_et_alerte(self):
        ecarts = recurrents.ecarts(self.cond)
        self.assertEqual([(l, q, r) for l, q, r, _ in ecarts], [(self.postes, Decimal("2"), Decimal("3"))])
        creees, alertes = recurrents.generer_echeances(date(2027, 1, 15))
        self.assertEqual(creees, [])
        self.assertIn("écart avec le parc", alertes[0])
        self.assertIn("Supervision poste : 2 facturé(s), 3 au parc", alertes[0])
        with self.assertRaises(ValidationError):
            recurrents.preparer_echeance(self.cond, date(2027, 1, 1), date(2027, 1, 31))
        f = recurrents.preparer_echeance(self.cond, date(2027, 1, 1), date(2027, 1, 31), forcer=True)
        self.assertEqual(f.lignes.first().quantite, Decimal("2"))

    def test_aligner_puis_facturer(self):
        self.assertEqual(recurrents.aligner_sur_parc(self.cond), [self.postes])
        self.postes.refresh_from_db()
        self.assertEqual(self.postes.quantite, Decimal("3"))
        creees, alertes = recurrents.generer_echeances(date(2027, 1, 15))
        self.assertEqual((len(creees), alertes), (1, []))

    def test_controle_non_coche_ou_option_absente(self):
        self.cond.controle_parc = False
        self.cond.save()
        self.assertEqual(recurrents.ecarts(self.cond), [])
        self.cond.controle_parc = True
        self.cond.save()
        with override_settings(PSA_OPTIONS=CONTRATS):
            self.assertEqual(recurrents.ecarts(self.cond), [])
            self.assertEqual(len(recurrents.generer_echeances(date(2027, 1, 15))[0]), 1)

    def test_detail_du_perimetre_sur_la_facture(self):
        self.cond.detail_perimetre = True
        self.cond.save()
        f = recurrents.preparer_echeance(self.cond, date(2027, 1, 1), date(2027, 1, 31), forcer=True)
        self.assertIn("Appareils couverts (4) :", f.mentions)
        self.assertIn("Ordinateur · Mac 0 · C00", f.mentions)
        self.assertNotIn("Ancien", f.mentions)
        self.assertIn("Utilisateurs couverts (1) : Sophie Duval", f.mentions)


@override_settings(PSA_OPTIONS=CONTRATS)
class Arrondis(TestCase):
    def setUp(self):
        self.pro = Client.objects.create(nom="Menuiserie Duval", statut="client")
        self.c, self.cond = contrat(self.pro, type=Contrat.Type.REGIE, arrondi_minutes=5,
                                    minimum_sur_place_minutes=60, minimum_distance_minutes=10)
        self.ticket = Ticket.objects.create(sujet="Imprimante muette", client=self.pro, contrat=self.c)

    def test_regles_du_contrat(self):
        D, S = SaisieTemps.Mode.DISTANCE, SaisieTemps.Mode.SUR_PLACE
        self.assertEqual([arrondir_duree(m, D, self.c) for m in (0, 3, 11, 20)], [0, 10, 15, 20])
        self.assertEqual([arrondir_duree(m, S, self.c) for m in (10, 62)], [60, 65])
        self.assertEqual(arrondir_duree(11, D), 15)  # sans contrat : quart d'heure

    def test_saisie_de_temps_suit_le_contrat(self):
        s = SaisieTemps.objects.create(ticket=self.ticket, date=date(2027, 1, 5), duree_reelle_min=22)
        self.assertEqual(s.duree_facturee_min, 25)

    def test_contrat_sans_conditions_garde_le_quart_d_heure(self):
        autre = Contrat.objects.create(client=self.pro, type=Contrat.Type.REGIE, debut=date(2027, 1, 1))
        self.assertEqual(arrondir_duree(22, SaisieTemps.Mode.DISTANCE, autre), 30)

    @override_settings(PSA_OPTIONS=frozenset())
    def test_option_desactivee_arrondi_par_defaut(self):
        self.assertEqual(arrondir_duree(22, SaisieTemps.Mode.DISTANCE, self.c), 30)

    def test_regle_lisible(self):
        self.assertEqual(self.cond.regle_arrondi_lisible,
                         "par tranche de 5 min entamée, 60 min minimum sur place, 10 min minimum à distance")


@override_settings(PSA_OPTIONS=CONTRATS)
class DepuisLaCommande(TestCase):
    def setUp(self):
        self.pro = Client.objects.create(nom="Menuiserie Duval", statut="client")
        self.c, self.cond = contrat(self.pro)
        self.bon = BonCommande.objects.create(client=self.pro, objet="Infogérance")
        LigneBonCommande.objects.create(bon_commande=self.bon, libelle="MacBook Air", prix_unitaire=Decimal("1000"))
        LigneBonCommande.objects.create(bon_commande=self.bon, libelle="Supervision", quantite=4,
                                        prix_unitaire=Decimal("20"), remise=Decimal("10"), recurrent=True)
        LigneBonCommande.objects.create(bon_commande=self.bon, libelle="Microsoft 365", quantite=4,
                                        prix_unitaire=Decimal("11.70"), recurrent=True)

    def test_reprend_les_lignes_mensuelles(self):
        creees = recurrents.reprendre_commande(self.cond, self.bon)
        self.assertEqual([(l.libelle, l.quantite, l.prix_mensuel) for l in creees],
                         [("Supervision", Decimal("4"), Decimal("18.00")),
                          ("Microsoft 365", Decimal("4"), Decimal("11.70"))])

    def test_refuse_un_autre_client(self):
        autre = Client.objects.create(nom="Cabinet Morel", statut="client")
        _, cond = contrat(autre)
        with self.assertRaises(ValidationError):
            recurrents.reprendre_commande(cond, self.bon)

    def test_refuse_si_le_devis_facture_deja_ses_mensualites(self):
        prop = devis(self.pro)
        prop.echeancier.mensuel_debut = date(2027, 1, 1)
        prop.echeancier.save()
        bon = BonCommande.objects.filter(proposition=prop).first() or \
            BonCommande.objects.create(client=self.pro, proposition=prop)
        LigneBonCommande.objects.create(bon_commande=bon, libelle="Supervision", prix_unitaire=Decimal("15"),
                                        recurrent=True)
        with self.assertRaisesMessage(ValidationError, "facturées deux fois"):
            recurrents.reprendre_commande(self.cond, bon)


@override_settings(PSA_OPTIONS=TOUTES)
class Emission(BasePennylane):
    def setUp(self):
        super().setUp()
        self.faux.__class__ = FauxPennylaneFactures
        debut = timezone.localdate().replace(day=1) - timedelta(days=40)
        self.contrat, self.cond = contrat(self.pro, debut=debut.replace(day=1), finaliser=True)
        ligne(self.cond)

    def test_synchro_planifiee_emet_les_echeances(self):
        journal = lancer(self.c, "mensualites")
        self.assertEqual(journal.statut, "ok")
        echeances = Facture.objects.filter(genre=Facture.Genre.CONTRAT)
        self.assertGreaterEqual(echeances.count(), 2)
        self.assertFalse(echeances.exclude(statut=Facture.Statut.EMISE).exists())

    def test_ecart_signale_dans_le_journal(self):
        self.cond.controle_parc = True
        self.cond.save()
        Perimetre.objects.create(contrat=self.contrat)
        self.cond.lignes.update(compteur=LigneContrat.Compteur.APPAREILS)
        journal = lancer(self.c, "mensualites")
        self.assertEqual(journal.erreurs, 1)
        self.assertFalse(Facture.objects.filter(genre=Facture.Genre.CONTRAT).exists())

    @override_settings(PSA_OPTIONS=frozenset())
    def test_option_absente_aucune_echeance(self):
        lancer(self.c, "mensualites")
        self.assertFalse(Facture.objects.filter(genre=Facture.Genre.CONTRAT).exists())


@override_settings(PSA_OPTIONS=TOUTES)
class Ecrans(TestCase):
    def setUp(self):
        self.pro = Client.objects.create(nom="Menuiserie Duval", statut="client")
        self.c, self.cond = contrat(self.pro, debut=timezone.localdate().replace(day=1))
        ligne(self.cond)
        camille = User.objects.create_user("camille", password="x", is_staff=True)
        GroupeAuthentik.objects.get_or_create(nom="Sales")[0].membres.add(camille)
        self.client.force_login(camille)

    def test_pages(self):
        r = self.client.get("/facturation/contrats/")
        self.assertContains(r, "Contrats récurrents")
        self.assertContains(r, "Préparer 1 échéance")
        r = self.client.get(f"/facturation/contrats/{self.c.pk}/")
        self.assertContains(r, "Conditions du contrat")
        self.assertContains(r, "Contrôle parc")
        self.assertContains(self.client.get("/contrats/"), f"/facturation/contrats/{self.c.pk}/")
        self.assertContains(self.client.get("/facturation/"), "Contrats récurrents")

    def test_pages_avec_ecart(self):
        self.cond.controle_parc = True
        self.cond.save()
        self.cond.lignes.update(compteur=LigneContrat.Compteur.APPAREILS)
        self.assertContains(self.client.get("/facturation/contrats/"), "1 contrat en écart avec le parc")
        r = self.client.get(f"/facturation/contrats/{self.c.pk}/")
        self.assertContains(r, "Aligner les quantités sur le parc")
        self.assertContains(r, "malgré l'écart")
        self.client.post(f"/facturation/contrats/{self.c.pk}/action/", {"action": "aligner"})
        self.assertEqual(self.cond.lignes.get().quantite, Decimal("0"))

    def test_preparer_depuis_l_ecran(self):
        r = self.client.post(f"/facturation/contrats/{self.c.pk}/action/", {"action": "preparer"})
        self.assertEqual(r.status_code, 302)
        self.assertEqual(Facture.objects.filter(contrat=self.c).count(), 1)
        self.client.post("/facturation/contrats/preparer/")
        self.assertEqual(Facture.objects.filter(contrat=self.c).count(), 1)

    def test_enregistrer_les_conditions(self):
        donnees = {"periodicite": "3", "terme": "echoir", "taux_tva": "FR_200", "delai_paiement": "30",
                   "engagement_mois": "12", "preavis_mois": "2", "facturer": "on", "arrondi_minutes": "5",
                   "lignes-TOTAL_FORMS": "1", "lignes-INITIAL_FORMS": "0", "lignes-MIN_NUM_FORMS": "0",
                   "lignes-MAX_NUM_FORMS": "1000", "lignes-0-libelle": "Sauvegarde", "lignes-0-quantite": "1",
                   "lignes-0-prix_mensuel": "12", "lignes-0-unite": "", "lignes-0-compteur": ""}
        r = self.client.post(f"/facturation/contrats/{self.c.pk}/", donnees)
        self.assertEqual(r.status_code, 302, getattr(r, "context", None) and r.context["form"].errors)
        self.cond.refresh_from_db()
        self.assertEqual((self.cond.periodicite, self.cond.engagement_mois, self.cond.arrondi_minutes), (3, 12, 5))
        self.assertEqual(self.cond.lignes.count(), 2)

    @override_settings(PSA_OPTIONS=frozenset())
    def test_option_desactivee_404(self):
        self.assertEqual(self.client.get("/facturation/contrats/").status_code, 404)
        self.assertEqual(self.client.get(f"/facturation/contrats/{self.c.pk}/").status_code, 404)
        self.assertNotContains(self.client.get("/contrats/"), "/facturation/contrats/")
        self.assertNotContains(self.client.get("/facturation/"), "Contrats récurrents")
