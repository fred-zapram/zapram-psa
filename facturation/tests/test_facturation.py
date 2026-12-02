"""Facturation d'un devis accepté : règles de préparation, puis émission dans une fausse API Pennylane."""
from datetime import date
from decimal import Decimal

from django.contrib.auth.models import User
from django.core.exceptions import ValidationError
from django.test import TestCase
from django.urls import reverse

from clients.models import Client, Site
from commercial.models import Etape, LigneProposition, Opportunite, Proposition
from droits.models import GroupeAuthentik
from integrations.execution import lancer
from integrations.models import Integration
from integrations_pennylane import services as pl
from integrations_pennylane.models import Document
from integrations_pennylane.tests.test_pennylane import Base as BasePennylane
from integrations_pennylane.tests.test_pennylane import FauxPennylane

from facturation import services
from facturation.models import Echeancier, Facture, ajouter_mois


def devis(client, statut=Proposition.Statut.ACCEPTEE, ponctuel=True, mensuel=True):
    etape = Etape.objects.filter(nature="en_cours").first() or Etape.objects.create(nom="En cours")
    affaire = Opportunite.objects.create(client=client, intitule="Parc Mac", etape=etape)
    prop = Proposition.objects.create(opportunite=affaire, objet="Renouvellement du parc")
    if ponctuel:
        LigneProposition.objects.create(proposition=prop, libelle="MacBook Air", quantite=2,
                                        prix_unitaire=Decimal("1000"))
        LigneProposition.objects.create(proposition=prop, libelle="Installation", quantite=1,
                                        prix_unitaire=Decimal("500"))
    if mensuel:
        LigneProposition.objects.create(proposition=prop, libelle="Supervision", quantite=3,
                                        prix_unitaire=Decimal("15"), recurrent=True)
    if statut != Proposition.Statut.BROUILLON:
        prop.statut = statut
        with TestCase.captureOnCommitCallbacks(execute=True):
            prop.save()
    return prop


class Outils(TestCase):
    def test_ajouter_mois(self):
        self.assertEqual(ajouter_mois(date(2027, 1, 31)), date(2027, 2, 28))
        self.assertEqual(ajouter_mois(date(2027, 11, 15), 3), date(2028, 2, 15))


class Preparation(TestCase):
    def setUp(self):
        self.client_pro = Client.objects.create(nom="Menuiserie Duval", statut="client")
        self.prop = devis(self.client_pro)
        self.e = self.prop.echeancier

    def test_devis_accepte_ouvre_l_echeancier_et_prepare_l_acompte(self):
        self.assertEqual(self.e.client, self.client_pro)
        acompte = self.e.factures.get()
        self.assertEqual((acompte.genre, acompte.statut), (Facture.Genre.ACOMPTE, Facture.Statut.A_EMETTRE))
        self.assertEqual(acompte.total_ht, Decimal("750.00"))  # 30 % de 2 500
        self.assertEqual(acompte.total_ttc, Decimal("900.00"))
        self.assertEqual(acompte.reference, f"{self.prop.numero}-AC1")
        self.assertIn(f"devis {self.prop.numero}", acompte.lignes.get().libelle)
        self.assertEqual(acompte.numero, "")  # jamais de numéro fabriqué par le PSA

    def test_devis_non_accepte(self):
        prop = devis(self.client_pro, statut=Proposition.Statut.ENVOYEE)
        self.assertFalse(Echeancier.objects.filter(proposition=prop).exists())
        with self.assertRaises(ValidationError):
            services.ouvrir_echeancier(prop)

    def test_acomptes_plafonnes_a_100_pourcent(self):
        services.preparer_acompte(self.e, 60)
        with self.assertRaisesMessage(ValidationError, "dépasseraient"):
            services.preparer_acompte(self.e, 20)
        self.assertEqual(self.e.acomptes.count(), 2)
        self.assertEqual(self.e.acomptes.last().reference, f"{self.prop.numero}-AC1")

    def test_solde_exige_des_acomptes_emis_puis_les_deduit(self):
        acompte = self.e.acomptes.get()
        with self.assertRaisesMessage(ValidationError, "Émettre d'abord les acomptes"):
            services.preparer_solde(self.e)
        Facture.objects.filter(pk=acompte.pk).update(statut=Facture.Statut.EMISE, numero="F-2027-001",
                                                     date=date(2027, 1, 15))
        solde = services.preparer_solde(self.e)
        self.assertEqual(solde.genre, Facture.Genre.SOLDE)
        self.assertEqual(solde.total_ht, Decimal("1750.00"))
        lignes = list(solde.lignes.all())
        self.assertEqual([l.libelle for l in lignes][:2], ["MacBook Air", "Installation"])
        self.assertEqual(lignes[-1].libelle, "Acompte déjà facturé : facture n° F-2027-001 du 15/01/2027")
        self.assertIn("F-2027-001", solde.mentions)
        self.assertEqual(self.e.reste_ponctuel, Decimal("0"))
        with self.assertRaises(ValidationError):
            services.preparer_solde(self.e)
        with self.assertRaises(ValidationError):
            services.preparer_acompte(self.e, 10)

    def test_remise_de_ligne(self):
        ligne = self.prop.lignes.get(libelle="Installation")
        ligne.remise = Decimal("10.00")
        ligne.save()
        services.annuler(self.e.acomptes.get())
        totale = services.preparer_solde(self.e)
        installation = totale.lignes.get(libelle__startswith="Installation")
        self.assertEqual(installation.libelle, "Installation (remise 10 %)")
        self.assertEqual((installation.prix_unitaire, installation.total), (Decimal("450.00"), Decimal("450.00")))

    def test_facture_totale_sans_acompte(self):
        services.annuler(self.e.acomptes.get())
        totale = services.preparer_solde(self.e)
        self.assertEqual((totale.genre, totale.total_ht), (Facture.Genre.TOTALE, Decimal("2500.00")))
        self.assertEqual(totale.lignes.count(), 2)  # les lignes mensuelles n'y sont pas

    def test_mensualites_a_echoir_et_echu(self):
        self.e.mensuel_debut = date(2027, 1, 10)
        self.e.save()
        self.assertEqual(self.e.periodes(date(2027, 3, 9)),
                         [(date(2027, 1, 10), date(2027, 2, 9)), (date(2027, 2, 10), date(2027, 3, 9))])
        self.e.terme = Echeancier.Terme.ECHU
        self.assertEqual(len(self.e.periodes(date(2027, 3, 9))), 1)
        self.e.terme = Echeancier.Terme.ECHOIR
        self.e.mensuel_fin = date(2027, 2, 20)
        self.assertEqual(self.e.periodes(date(2027, 6, 1))[-1], (date(2027, 2, 10), date(2027, 2, 20)))

    def test_generer_mensualites_sans_doublon(self):
        self.e.mensuel_debut = date(2027, 1, 1)
        self.e.save()
        creees = services.generer_mensualites(date(2027, 2, 15))
        self.assertEqual(len(creees), 2)
        janvier = creees[0]
        self.assertEqual(janvier.total_ht, Decimal("45.00"))
        self.assertIn("du 01/01/2027 au 31/01/2027", janvier.lignes.get().libelle)
        self.assertEqual(services.generer_mensualites(date(2027, 2, 15)), [])
        self.e.actif = False
        self.e.save()
        self.assertEqual(services.generer_mensualites(date(2027, 5, 1)), [])

    def test_avoir_sur_facture_emise_seulement(self):
        acompte = self.e.acomptes.get()
        with self.assertRaisesMessage(ValidationError, "s'annule simplement"):
            services.preparer_avoir(acompte)
        Facture.objects.filter(pk=acompte.pk).update(statut=Facture.Statut.EMISE, numero="F-2027-001")
        acompte.refresh_from_db()
        avoir = services.preparer_avoir(acompte)
        self.assertEqual((avoir.genre, avoir.total_ht, avoir.facture_origine), (Facture.Genre.AVOIR,
                                                                                 Decimal("-750.00"), acompte))
        self.assertIn("F-2027-001", avoir.mentions)
        self.assertEqual(self.e.deja_facture_ponctuel, Decimal("0"))
        with self.assertRaises(ValidationError):
            services.preparer_avoir(acompte)
        with self.assertRaises(ValidationError):
            services.annuler(acompte)


class FauxPennylaneFactures(FauxPennylane):
    """Ajoute la création, la recherche et la finalisation des factures clients."""

    def repondre(self, methode, chemin, params, corps):
        if chemin == "customer_invoices" and methode == "POST":
            brouillon = corps.get("draft", False)
            ht = sum(Decimal(l["raw_currency_unit_price"]) * Decimal(str(l["quantity"])) for l in corps["invoice_lines"])
            f = {"id": self.nouvel_id(), "invoice_number": None if brouillon else f"F-2027-{len(self.factures) + 1:03d}",
                 "status": "draft" if brouillon else ("credit_note" if ht < 0 else "upcoming"),
                 "draft": brouillon, "paid": False, "label": corps.get("pdf_invoice_subject", ""),
                 "date": corps["date"], "deadline": corps["deadline"], "customer": {"id": corps["customer_id"]},
                 "external_reference": corps["external_reference"], "currency_amount_before_tax": str(ht),
                 "currency_amount": str(ht * Decimal("1.2")), "remaining_amount_with_tax": str(ht * Decimal("1.2")),
                 "updated_at": "2027-01-15T10:00:00Z"}
            self.factures[f["id"]] = f
            return f
        if chemin.startswith("customer_invoices/") and chemin.endswith("/finalize") and methode == "PUT":
            f = self.factures[int(chemin.split("/")[1])]
            f.update(draft=False, status="upcoming", invoice_number=f"F-2027-{len(self.factures):03d}")
            return f
        return super().repondre(methode, chemin, params, corps)


class Emission(BasePennylane):
    def setUp(self):
        super().setUp()
        self.faux.__class__ = FauxPennylaneFactures
        self.prop = devis(self.pro)
        self.e = self.prop.echeancier

    def appels(self, methode, chemin):
        return [a for a in self.faux.appels if a[0] == methode and a[1] == chemin]

    def test_acompte_emis_puis_solde(self):
        acompte = self.e.acomptes.get()
        pl.emettre_facture(self.c.api(), acompte, finaliser=True)
        acompte.refresh_from_db()
        self.assertEqual((acompte.statut, acompte.numero), (Facture.Statut.EMISE, "F-2027-001"))
        corps = self.appels("POST", "customer_invoices")[0][3]
        self.assertEqual(corps["external_reference"], acompte.reference)
        self.assertFalse(corps["draft"])
        self.assertEqual(corps["invoice_lines"][0]["raw_currency_unit_price"], "750.00")
        self.assertEqual(corps["invoice_lines"][0]["vat_rate"], "FR_200")
        self.assertIn("Facture d'acompte de 30 %", corps["pdf_invoice_free_text"])
        document = Document.objects.get(pennylane_id=acompte.pennylane_id)
        self.assertEqual(document.proposition, self.prop)
        solde = services.preparer_solde(self.e)
        pl.emettre_facture(self.c.api(), solde, finaliser=True)
        corps = self.appels("POST", "customer_invoices")[1][3]
        self.assertEqual(corps["invoice_lines"][-1]["raw_currency_unit_price"], "-750.00")
        self.assertEqual(len(self.appels("POST", "company_customers")), 1)  # client créé une seule fois

    def test_brouillon_puis_finalisation_et_relecture(self):
        acompte = self.e.acomptes.get()
        pl.emettre_facture(self.c.api(), acompte)
        acompte.refresh_from_db()
        self.assertEqual((acompte.statut, acompte.numero), (Facture.Statut.BROUILLON, ""))
        pl.finaliser_facture(self.c.api(), acompte)
        acompte.refresh_from_db()
        self.assertEqual(acompte.statut, Facture.Statut.EMISE)
        self.assertTrue(acompte.numero)
        self.faux.factures[acompte.pennylane_id].update(paid=True, status="paid", remaining_amount_with_tax="0")
        lancer(self.c, "documents")
        acompte.refresh_from_db()
        self.assertTrue(acompte.payee)
        self.assertEqual(acompte.statut_lisible, "Payée")

    def test_brouillon_supprime_dans_pennylane(self):
        acompte = self.e.acomptes.get()
        pl.emettre_facture(self.c.api(), acompte)
        acompte.refresh_from_db()
        del self.faux.factures[acompte.pennylane_id]
        lancer(self.c, "documents")
        acompte.refresh_from_db()
        self.assertEqual((acompte.statut, acompte.pennylane_id), (Facture.Statut.A_EMETTRE, None))

    def test_pas_de_doublon_apres_un_essai_perdu(self):
        acompte = self.e.acomptes.get()
        self.faux.factures[999] = {"id": 999, "invoice_number": "F-2027-009", "status": "upcoming", "draft": False,
                                   "external_reference": acompte.reference, "customer": {"id": 1},
                                   "date": "2027-01-15", "paid": False}
        pl.emettre_facture(self.c.api(), acompte, finaliser=True)
        acompte.refresh_from_db()
        self.assertEqual((acompte.pennylane_id, acompte.numero), (999, "F-2027-009"))
        self.assertEqual(self.appels("POST", "customer_invoices"), [])

    def test_avoir_lie_a_la_facture(self):
        acompte = self.e.acomptes.get()
        pl.emettre_facture(self.c.api(), acompte, finaliser=True)
        acompte.refresh_from_db()
        avoir = services.preparer_avoir(acompte)
        pl.emettre_facture(self.c.api(), avoir, finaliser=True)
        corps = self.appels("POST", "customer_invoices")[-1][3]
        self.assertEqual(corps["credited_invoice_id"], acompte.pennylane_id)
        self.assertEqual(corps["invoice_lines"][0]["raw_currency_unit_price"], "-750.00")

    def test_erreur_gardee_sur_la_facture(self):
        Site.objects.filter(client=self.pro).delete()
        acompte = self.e.acomptes.get()
        with self.assertRaises(pl.ErreurConnecteur):
            pl.emettre_facture(self.c.api(), acompte, finaliser=True)
        acompte.refresh_from_db()
        self.assertEqual(acompte.statut, Facture.Statut.ERREUR)
        self.assertIn("Adresse de facturation", acompte.erreur)
        self.assertTrue(acompte.envoyable)

    def test_synchro_des_mensualites(self):
        self.e.mensuel_debut = date(2026, 11, 1)
        self.e.finaliser_mensualites = True
        self.e.save()
        journal = lancer(self.c, "mensualites")
        self.assertEqual(journal.statut, "ok")
        mensualites = Facture.objects.filter(genre=Facture.Genre.MENSUELLE)
        self.assertGreaterEqual(mensualites.count(), 2)
        self.assertFalse(mensualites.exclude(statut=Facture.Statut.EMISE).exists())
        nb = len(self.appels("POST", "customer_invoices"))
        lancer(self.c, "mensualites")
        self.assertEqual(len(self.appels("POST", "customer_invoices")), nb)


class Ecrans(BasePennylane):
    def setUp(self):
        super().setUp()
        self.faux.__class__ = FauxPennylaneFactures
        self.camille = User.objects.create_user("camille", password="x", is_staff=True)
        GroupeAuthentik.objects.get_or_create(nom="Sales")[0].membres.add(self.camille)
        self.client.force_login(self.camille)
        self.prop = devis(self.pro)
        self.e = self.prop.echeancier

    def test_parcours(self):
        page = self.client.get(reverse("proposition", args=[self.prop.pk]))
        self.assertContains(page, "Ouvrir l'échéancier")
        page = self.client.get(reverse("facturation"))
        self.assertContains(page, self.prop.numero)
        self.assertContains(page, "À émettre")
        page = self.client.get(reverse("echeancier", args=[self.e.pk]))
        self.assertContains(page, "Facture de solde")
        acompte = self.e.acomptes.get()
        page = self.client.post(reverse("facture_action", args=[acompte.pk]), {"action": "emettre"}, follow=True)
        self.assertContains(page, "F-2027-001")
        reponse = self.client.post(reverse("echeancier_preparer", args=[self.e.pk]), {"quoi": "solde"}, follow=True)
        self.assertContains(reponse, "Facture de solde")
        self.assertContains(reponse, "Acompte déjà facturé")

    def test_panneau_sur_le_bon_de_commande(self):
        from commandes.models import BonCommande
        bc = BonCommande.objects.filter(proposition=self.prop).first()
        if bc is None:
            self.skipTest("bon de commande non créé à l'acceptation")
        page = self.client.get(f"/commandes/{bc.pk}/")
        self.assertContains(page, "Ouvrir l'échéancier")

    def test_modifier_une_facture_a_emettre(self):
        acompte = self.e.acomptes.get()
        ligne = acompte.lignes.get()
        donnees = {"date": "2027-01-20", "objet": "Acompte", "mentions": "",
                   "lignes-TOTAL_FORMS": "2", "lignes-INITIAL_FORMS": "1", "lignes-MIN_NUM_FORMS": "0",
                   "lignes-MAX_NUM_FORMS": "1000",
                   "lignes-0-id": ligne.pk, "lignes-0-facture": acompte.pk, "lignes-0-libelle": ligne.libelle,
                   "lignes-0-quantite": "1", "lignes-0-prix_unitaire": "700", "lignes-0-unite": "",
                   "lignes-0-taux_tva": "FR_200",
                   "lignes-1-libelle": "", "lignes-1-quantite": "1", "lignes-1-prix_unitaire": "",
                   "lignes-1-unite": "", "lignes-1-taux_tva": "FR_200"}
        reponse = self.client.post(reverse("facture_modifier", args=[acompte.pk]), donnees)
        self.assertRedirects(reponse, reverse("facture", args=[acompte.pk]))
        self.assertEqual(acompte.total_ht, Decimal("700.00"))

    def test_emission_impossible_sans_pennylane(self):
        Integration.objects.filter(code="pennylane").update(active=False)
        acompte = self.e.acomptes.get()
        page = self.client.get(reverse("facture", args=[acompte.pk]))
        self.assertContains(page, "pas encore activé")
        self.assertNotContains(page, 'value="emettre"')
        page = self.client.post(reverse("facture_action", args=[acompte.pk]), {"action": "emettre"}, follow=True)
        self.assertContains(page, "n&#x27;est pas activé")

    def test_reserve_au_module_commercial(self):
        autre = User.objects.create_user("tech", password="x", is_staff=True)
        self.client.force_login(autre)
        self.assertEqual(self.client.get(reverse("facturation")).status_code, 403)
