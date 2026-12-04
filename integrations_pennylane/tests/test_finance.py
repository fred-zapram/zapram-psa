"""Option « pennylane » (PSA_OPTIONS) : trésorerie, factures fournisseurs, mandats, alerte impayés, FEC.

Fausse API Pennylane en mémoire, aucun appel réseau."""
from datetime import date, timedelta
from decimal import Decimal

from django.contrib.auth.models import User
from django.test import override_settings
from django.urls import reverse
from django.utils import timezone

from clients.models import Contact
from commercial.models import Etape, LigneProposition, Opportunite, Proposition
from droits.models import GroupeAuthentik
from integrations.execution import lancer
from integrations.models import JournalSynchro
from support.models import Ticket

from integrations_pennylane import finance, services
from integrations_pennylane.models import CompteBancaire, ExportFec, FactureFournisseur, Mandat, Transaction

from .test_pennylane import Base, FauxPennylane, facture

AVEC = override_settings(PSA_OPTIONS=frozenset({"pennylane"}))
SANS = override_settings(PSA_OPTIONS=frozenset())


def iso(jours):
    return (timezone.localdate() - timedelta(days=jours)).isoformat()


class FauxPennylaneFinance(FauxPennylane):
    """Ajoute les routes banque, achats, mandats et exports à la fausse API."""

    def __init__(self):
        super().__init__()
        self.comptes, self.transactions, self.fournisseurs, self.achats = {}, {}, {}, {}
        self.sepa, self.gocardless, self.fecs = {}, {}, {}
        self.mails_mandat = []

    def repondre(self, methode, chemin, params, corps):
        listes = {"bank_accounts": self.comptes, "suppliers": self.fournisseurs, "sepa_mandates": self.sepa,
                  "gocardless_mandates": self.gocardless}
        if methode == "GET" and chemin in listes:
            return self.page(list(listes[chemin].values()), params)
        if methode == "GET" and chemin in ("transactions", "supplier_invoices"):
            elements = list((self.transactions if chemin == "transactions" else self.achats).values())
            import json
            for f in json.loads(params.get("filter", "[]")):
                if f["field"] == "date" and f["operator"] == "gteq":
                    elements = [e for e in elements if e["date"] >= f["value"]]
            return self.page(elements, {k: v for k, v in params.items() if k != "filter"})
        if chemin == "gocardless_mandates/mail_requests" and methode == "POST":
            self.mails_mandat.append(corps)
            return None
        if chemin == "exports/fecs" and methode == "POST":
            e = {"id": self.nouvel_id(), "status": "pending", **corps}
            self.fecs[e["id"]] = e
            return e
        if chemin.startswith("exports/fecs/"):
            e = self.fecs[int(chemin.split("/")[2])]
            return {"id": e["id"], "status": e["status"],
                    "file_url": "https://app.pennylane.com/exports/fec.txt" if e["status"] == "ready" else None}
        return super().repondre(methode, chemin, params, corps)


class BaseFinance(Base):
    def setUp(self):
        super().setUp()
        ancien = self.faux
        self.faux = FauxPennylaneFinance()
        self.faux.suivant_id = ancien.suivant_id
        from unittest import mock
        patch = mock.patch("integrations_pennylane.api._ouvrir", self.faux)
        patch.start()
        self.addCleanup(patch.stop)
        self.cpl = self.pennylane_client(name="Menuiserie Duval", external_reference=self.pro.code_client)
        lancer(self.c, "clients")


@SANS
class SansOption(BaseFinance):
    def test_rien_ne_change_sans_l_option(self):
        self.assertFalse(finance.option_active())
        self.assertEqual([s.code for s in self.c.synchros], ["clients", "documents", "mensualites"])
        self.assertEqual(len(self.c.menu), 2)
        self.assertIsNone(self.c.panneau_ticket)
        self.assertNotIn("vat_number", services.corps_client(self.pro, creation=True))
        self.assertEqual(services.corps_client(self.pro, creation=True)["emails"], ["compta@duval.fr"])
        self.assertIsNone(finance.alerte_impayes(self.pro))

    def test_ecrans_en_404(self):
        admin = User.objects.create_superuser("admin", password="x")
        admin.is_staff = True
        admin.save()
        self.client.force_login(admin)
        for nom in ("pennylane_tresorerie", "pennylane_achats", "pennylane_comptabilite"):
            self.assertEqual(self.client.get(reverse(nom)).status_code, 404, nom)

    def test_synchro_finance_refusee(self):
        journal = lancer(self.c, "banque")
        self.assertNotEqual(journal.statut, "ok")
        self.assertFalse(self.faux.appels and any(a[1] == "bank_accounts" for a in self.faux.appels))


@AVEC
class Banque(BaseFinance):
    def test_synchros_declarees(self):
        self.assertEqual([s.code for s in self.c.synchros],
                         ["clients", "documents", "mensualites", "banque", "fournisseurs", "mandats"])

    def test_comptes_et_operations(self):
        self.faux.comptes = {1: {"id": 1, "name": "Compte courant", "currency": "EUR", "balance": "12500.40",
                                 "updated_at": "2026-12-01T08:00:00Z"},
                             2: {"id": 2, "name": "Livret", "currency": "EUR", "balance": "30000"}}
        self.faux.transactions = {
            10: {"id": 10, "label": "VIR DUVAL", "date": iso(3), "amount": "240.00", "currency": "EUR",
                 "attachment_required": False, "bank_account": {"id": 1}, "customer": {"id": self.cpl["id"]},
                 "supplier": None, "archived_at": None},
            11: {"id": 11, "label": "CB OVH", "date": iso(10), "amount": "-35.99", "currency": "EUR",
                 "attachment_required": True, "bank_account": {"id": 1}, "customer": None,
                 "supplier": {"id": 77}, "archived_at": None},
            12: {"id": 12, "label": "Ancienne", "date": iso(400), "amount": "1", "bank_account": {"id": 1}},
        }
        journal = lancer(self.c, "banque")
        self.assertEqual(journal.statut, "ok", journal.message)
        self.assertEqual(finance.tresorerie()[1], Decimal("42500.40"))
        self.assertEqual(Transaction.objects.count(), 2)  # la vieille opération est hors fenêtre
        vir = Transaction.objects.get(pennylane_id=10)
        self.assertEqual((vir.client, vir.compte.nom, vir.montant), (self.pro, "Compte courant", Decimal("240.00")))
        self.assertTrue(Transaction.objects.get(pennylane_id=11).a_justifier)
        # Compte fermé : retiré à la lecture suivante.
        del self.faux.comptes[2]
        lancer(self.c, "banque")
        self.assertEqual(CompteBancaire.objects.count(), 1)


@AVEC
class Achats(BaseFinance):
    def achat(self, id_, payee=False, statut="to_be_paid", jours=5, echeance=10, reste="600.00"):
        return {"id": id_, "label": "Licences", "invoice_number": f"FA-{id_}", "supplier": {"id": 77},
                "date": iso(jours), "deadline": (timezone.localdate() + timedelta(days=echeance)).isoformat(),
                "currency_amount": "600.00", "currency_amount_before_tax": "500.00", "paid": payee,
                "remaining_amount_with_tax": "0" if payee else reste, "payment_status": statut,
                "reconciled": payee, "archived_at": None, "updated_at": "2026-12-01T08:00:00Z"}

    def test_factures_fournisseurs(self):
        self.faux.fournisseurs = {77: {"id": 77, "name": "Grossiste Info", "reg_no": "987654321"}}
        self.faux.achats = {1: self.achat(1), 2: self.achat(2, payee=True, statut="fully_paid"),
                            3: self.achat(3, echeance=-4, reste="120.00"), 4: {**self.achat(4), "archived_at": "x"}}
        journal = lancer(self.c, "fournisseurs")
        self.assertEqual(journal.statut, "ok", journal.message)
        self.assertEqual(FactureFournisseur.objects.count(), 3)
        f1 = FactureFournisseur.objects.get(pennylane_id=1)
        self.assertEqual((f1.fournisseur, f1.siren, f1.reste_ttc, f1.statut_lisible),
                         ("Grossiste Info", "987654321", Decimal("600.00"), "À payer"))
        self.assertTrue(FactureFournisseur.objects.get(pennylane_id=3).en_retard)
        self.assertEqual([f.pennylane_id for f in finance.a_payer()], [3, 1])
        del self.faux.achats[1]
        lancer(self.c, "fournisseurs")
        self.assertFalse(FactureFournisseur.objects.filter(pennylane_id=1).exists())


@AVEC
class Mandats(BaseFinance):
    def test_mandats_sepa_et_gocardless(self):
        self.faux.sepa = {5: {"id": 5, "bank": "Banque Exemple", "bic": "XXXXFRPP", "iban": "FR76 3000 0000 0000 1234",
                              "identifier": "RUM-001", "signed_at": "2026-01-15", "customer": {"id": self.cpl["id"]}}}
        self.faux.gocardless = {6: {"id": 6, "external_reference": "MD123", "customer": {"id": 999},
                                    "status": "cancelled", "external_customer_account": "CU1",
                                    "external_customer_label": None, "created_at": "2026-02-01T00:00:00Z"}}
        journal = lancer(self.c, "mandats")
        self.assertEqual(journal.statut, "ok", journal.message)
        m = finance.mandat_actif(self.pro)
        self.assertEqual((m.reference, m.iban_fin, m.banque), ("RUM-001", "1234", "Banque Exemple"))
        self.assertFalse(Mandat.objects.filter(iban_fin__contains="FR76").exists())
        self.assertFalse(Mandat.objects.get(genre="gocardless").actif)

    def test_jeton_sans_portee_mandats(self):
        self.faux.erreurs.append((403, {"error": "scope"}, None))
        Mandat.objects.create(genre="sepa", pennylane_id=1, client=self.pro)
        journal = lancer(self.c, "mandats")
        self.assertTrue(Mandat.objects.filter(pennylane_id=1).exists())  # rien d'effacé
        self.assertTrue(any("non lus" in d["texte"] for d in journal.details))

    def test_demande_de_mandat(self):
        compta = Contact.objects.create(nom="Compta", email="factures@duval.fr")
        self.pro.contacts_facturation.add(compta)
        destinataires = finance.demander_mandat(self.c.api(), self.pro)
        self.assertEqual(destinataires, ["compta@duval.fr", "factures@duval.fr"])
        self.assertEqual(self.faux.mails_mandat[0]["customer_id"], self.cpl["id"])


@AVEC
class FicheClient(BaseFinance):
    def test_tva_intracom(self):
        self.assertEqual(finance.tva_intracom("404833048"), "FR83404833048")
        self.assertEqual(finance.tva_intracom("12"), "")

    def test_corps_client_complete(self):
        compta = Contact.objects.create(nom="Compta", email="factures@duval.fr")
        self.pro.contacts_facturation.add(compta)
        corps = services.corps_client(self.pro, creation=True)
        self.assertEqual(corps["vat_number"], finance.tva_intracom("123456789"))
        self.assertEqual(corps["emails"], ["compta@duval.fr", "factures@duval.fr"])
        self.assertNotIn("vat_number", services.corps_client(self.part, creation=True))


@AVEC
class Ecrans(BaseFinance):
    def setUp(self):
        super().setUp()
        self.camille = User.objects.create_user("camille", password="x", is_staff=True)
        GroupeAuthentik.objects.get_or_create(nom="Sales")[0].membres.add(self.camille)
        self.client.force_login(self.camille)
        self.faux.factures = {7: facture(7, self.cpl["id"], "late", "240.00")}
        lancer(self.c, "documents")

    def test_tresorerie_et_achats(self):
        CompteBancaire.objects.create(pennylane_id=1, nom="Compte courant", solde=Decimal("1000"))
        FactureFournisseur.objects.create(pennylane_id=1, fournisseur="Grossiste Info", numero="FA-1",
                                          reste_ttc=Decimal("50"), echeance=date(2020, 1, 1))
        page = self.client.get(reverse("pennylane_tresorerie"))
        self.assertContains(page, "Compte courant")
        page = self.client.get(reverse("pennylane_achats") + "?vue=retard")
        self.assertContains(page, "Grossiste Info")
        self.assertContains(self.client.get(reverse("pennylane_factures")), "Trésorerie")

    def test_alerte_impayes_sur_ticket_et_proposition(self):
        self.assertEqual(finance.alerte_impayes(self.pro), {"reste": Decimal("240.00"), "retards": 1})
        ticket = Ticket.objects.create(client=self.pro, sujet="Imprimante")
        self.assertEqual(self.c.contexte_ticket(ticket, None)["alerte"]["retards"], 1)
        self.client.force_login(User.objects.create_superuser("admin", password="x"))
        self.assertContains(self.client.get(reverse("ticket", args=[ticket.numero])), "1 facture en retard")
        etape = Etape.objects.first()
        prop = Proposition.objects.create(opportunite=Opportunite.objects.create(client=self.pro, intitule="P",
                                                                                 etape=etape))
        LigneProposition.objects.create(proposition=prop, libelle="Audit", quantite=1, prix_unitaire=500)
        self.assertContains(self.client.get(reverse("proposition", args=[prop.pk])), "impayée en retard")

    def test_mandat_sur_la_fiche_client(self):
        fiche = self.client.get(reverse("client", args=[self.pro.pk]))
        self.assertContains(fiche, "Demander un mandat")
        reponse = self.client.post(reverse("pennylane_demander_mandat", args=[self.pro.pk]),
                                   {"suivant": f"/clients/{self.pro.pk}/"}, follow=True)
        self.assertContains(reponse, "compta@duval.fr")
        self.assertTrue(JournalSynchro.objects.filter(action="demande_mandat", statut="ok").exists())

    def test_fec_reserve_aux_administrateurs(self):
        self.assertEqual(self.client.get(reverse("pennylane_comptabilite")).status_code, 403)
        admin = User.objects.create_superuser("admin", password="x")
        self.client.force_login(admin)
        self.client.post(reverse("pennylane_demander_fec"), {"debut": "2025-01-01", "fin": "2025-12-31"})
        export = ExportFec.objects.get()
        self.assertEqual((export.debut, export.statut, export.demande_par), (date(2025, 1, 1), "pending", admin))
        attente = self.client.get(reverse("pennylane_telecharger_fec", args=[export.pk]))
        self.assertEqual(attente.status_code, 302)
        self.assertEqual(attente["Location"], reverse("pennylane_comptabilite"))
        self.faux.fecs[export.pennylane_id]["status"] = "ready"
        pret = self.client.get(reverse("pennylane_telecharger_fec", args=[export.pk]))
        self.assertEqual(pret["Location"], "https://app.pennylane.com/exports/fec.txt")
        export.refresh_from_db()
        self.assertEqual(export.statut, "ready")
