from datetime import date, timedelta
from decimal import Decimal

from django.test import SimpleTestCase, TestCase, override_settings

from clients.models import Contrat, creer_grille_exemple
from support import heures_ouvrees as ho
from support.models import (PolitiqueSLA, RegleAutomatique, SaisieTemps, Ticket, arrondir_duree,
                            fin_forfait_par_defaut, forfait_actif, solde_forfait_minutes)
from support.services import creer_ticket

from .outils import donnees, paris


class HeuresOuvreesTests(TestCase):
    def test_jours_feries(self):
        feries = ho.jours_feries(2027)
        self.assertIn(date(2027, 3, 29), feries)   # lundi de Pâques 2027
        self.assertIn(date(2027, 5, 6), feries)    # Ascension
        self.assertIn(date(2027, 5, 17), feries)   # lundi de Pentecôte
        self.assertNotIn(date(2027, 3, 30), feries)

    def test_ajout_dans_la_journee_et_report(self):
        self.assertEqual(ho.ajouter(paris(2027, 1, 4, 10), timedelta(hours=4)), paris(2027, 1, 4, 14))
        # vendredi 16 h + 4 h ouvrées → lundi 11 h
        self.assertEqual(ho.ajouter(paris(2027, 1, 8, 16), timedelta(hours=4)), paris(2027, 1, 11, 11))
        # samedi → lundi 9 h + 1 h
        self.assertEqual(ho.ajouter(paris(2027, 1, 9, 15), timedelta(hours=1)), paris(2027, 1, 11, 10))
        # veille de jour férié : jeudi 31/12/2026 17 h + 2 h → lundi 4/1 10 h (1er janvier férié)
        self.assertEqual(ho.ajouter(paris(2026, 12, 31, 17), timedelta(hours=2)), paris(2027, 1, 4, 10))

    def test_duree_entre(self):
        self.assertEqual(ho.duree_entre(paris(2027, 1, 8, 17), paris(2027, 1, 11, 10)), timedelta(hours=2))


class SLATests(TestCase):
    def setUp(self):
        self.camille, self.pro, self.part, self.sophie, self.paul = donnees()

    def test_echeances_et_politique_specifique(self):
        PolitiqueSLA.objects.create(nom="Particuliers normale", priorite=2, type_client="part",
                                    premiere_reponse_heures=8, resolution_heures=27)
        t = Ticket.objects.create(sujet="x", client=self.pro, priorite=2, cree_le=paris(2027, 1, 4, 9))
        self.assertEqual(t.sla.type_client, "")
        self.assertEqual(t.premiere_reponse_due, paris(2027, 1, 4, 13))
        self.assertEqual(t.resolution_due, paris(2027, 1, 5, 18))
        t2 = Ticket.objects.create(sujet="y", client=self.part, priorite=2, cree_le=paris(2027, 1, 4, 9))
        self.assertEqual(t2.sla.type_client, "part")
        self.assertEqual(t2.resolution_due, paris(2027, 1, 6, 18))

    def test_pause_en_attente_client_repousse_l_echeance(self):
        t = Ticket.objects.create(sujet="x", client=self.pro, priorite=2, cree_le=paris(2027, 1, 4, 9))
        self.assertEqual(t.resolution_due, paris(2027, 1, 5, 18))
        t.statut = Ticket.Statut.ATTENTE_CLIENT
        t.appliquer_statut(paris(2027, 1, 4, 10))
        t.save()
        t = Ticket.objects.get(pk=t.pk)
        t.statut = Ticket.Statut.OUVERT
        t.appliquer_statut(paris(2027, 1, 4, 15))  # 5 h ouvrées de pause
        t._statut_initial = t.statut
        t.save()
        self.assertEqual(t.resolution_due, paris(2027, 1, 6, 14))
        self.assertIsNone(t.en_pause_depuis)

    def test_numerotation_et_changement_de_priorite(self):
        a = Ticket.objects.create(sujet="a", priorite=1)
        b = Ticket.objects.create(sujet="b", priorite=1)
        self.assertEqual((a.reference, b.reference), ("ASK-0001", "ASK-0002"))
        avant = b.resolution_due
        b.priorite = 4
        b.save()
        self.assertLess(b.resolution_due, avant)

    def test_resolution_puis_reouverture(self):
        t = Ticket.objects.create(sujet="x", client=self.pro)
        t.statut = Ticket.Statut.RESOLU
        t.save()
        self.assertIsNotNone(t.resolu_le)
        t.statut = Ticket.Statut.OUVERT
        t.save()
        self.assertIsNone(t.resolu_le)


class TempsEtForfaitTests(TestCase):
    def setUp(self):
        self.camille, self.pro, self.part, self.sophie, self.paul = donnees()
        creer_grille_exemple()

    def test_arrondis(self):
        D, P = SaisieTemps.Mode.DISTANCE, SaisieTemps.Mode.SUR_PLACE
        self.assertEqual([arrondir_duree(m, D) for m in (0, 1, 15, 16, 50)], [0, 15, 15, 30, 60])
        self.assertEqual([arrondir_duree(m, P) for m in (10, 60, 61, 95)], [60, 60, 75, 105])

    def test_forfait_d_un_an_et_decompte(self):
        f = Contrat.objects.create(client=self.part, type="heures", debut=date(2027, 2, 1), heures_incluses=5)
        self.assertEqual(f.fin, date(2028, 1, 31))
        self.assertEqual(fin_forfait_par_defaut(date(2028, 2, 29)), date(2029, 2, 27))
        t = Ticket.objects.create(sujet="x", client=self.part, site=self.part.sites.first())
        s = SaisieTemps.objects.create(ticket=t, date=date(2027, 3, 1), duree_reelle_min=20)
        self.assertEqual((s.forfait, s.duree_facturee_min), (f, 30))
        s2 = SaisieTemps.objects.create(ticket=t, date=date(2027, 3, 2), duree_reelle_min=40, mode="sur_place")
        self.assertEqual(s2.duree_facturee_min, 60)
        self.assertEqual(s2.frais_deplacement, Decimal("39.00"))  # 30 € × 1,3 en montagne
        self.assertEqual(solde_forfait_minutes(f), 5 * 60 - 90)
        self.assertIsNone(forfait_actif(self.part, date(2028, 2, 1)))  # expiré

    def test_forfait_epuise_passe_au_suivant(self):
        f1 = Contrat.objects.create(client=self.part, type="heures", debut=date(2027, 1, 1), heures_incluses=1)
        f2 = Contrat.objects.create(client=self.part, type="heures", debut=date(2027, 2, 1), heures_incluses=5)
        t = Ticket.objects.create(sujet="x", client=self.part)
        SaisieTemps.objects.create(ticket=t, date=date(2027, 3, 1), duree_reelle_min=60)
        self.assertEqual(forfait_actif(self.part, date(2027, 3, 2)), f2)
        self.assertEqual(solde_forfait_minutes(f1), 0)


class ReglesAutomatiquesTests(TestCase):
    def test_regle_securite_initiale(self):
        camille, pro, *_ = donnees()
        t = creer_ticket(sujet="Écran de rançon sur le poste", client=pro, notifier=False)
        self.assertEqual(t.priorite, 4)
        self.assertEqual(t.categorie.nom, "Sécurité")
        self.assertIn("sécurité", t.liste_etiquettes)

    def test_conditions(self):
        camille, pro, part, *_ = donnees()
        RegleAutomatique.objects.create(nom="Particuliers à Camille", si_type_client="part", assigner_a=camille,
                                        si_canal="portail")
        self.assertIsNone(creer_ticket(sujet="a", client=part, canal="telephone", notifier=False).assigne)
        self.assertEqual(creer_ticket(sujet="b", client=part, canal="portail", notifier=False).assigne, camille)
        self.assertIsNone(creer_ticket(sujet="c", client=pro, canal="portail", notifier=False).assigne)


@override_settings(SUPPORT_JOURS_OUVRES=[0, 1, 2, 3, 4, 5, 6], SUPPORT_HORAIRES=(0, 24))
class SansHorairesTests(TestCase):
    def test_horaires_reglables(self):
        self.assertEqual(ho.ajouter(paris(2027, 1, 9, 15), timedelta(hours=1)), paris(2027, 1, 9, 16))


class NumeroDeReferenceTests(SimpleTestCase):
    def test_prefixes(self):
        from support.models import numero_de_reference
        self.assertEqual(numero_de_reference("ASK-0042"), 42)
        self.assertEqual(numero_de_reference("zap-42"), 42)
        self.assertEqual(numero_de_reference(" 42 "), 42)
        self.assertIsNone(numero_de_reference("ASK-"))
        self.assertIsNone(numero_de_reference("Imprimante"))
