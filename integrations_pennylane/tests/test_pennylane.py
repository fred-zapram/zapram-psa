"""Connecteur Pennylane, avec une fausse API Pennylane (aucun appel réseau, aucun abonnement nécessaire)."""
import io
import json
import os
import urllib.error
import urllib.parse
from datetime import timedelta
from decimal import Decimal
from unittest import mock

from django.contrib.auth.models import User
from django.test import TestCase, override_settings
from django.urls import reverse
from django.utils import timezone

from clients.models import Client, Contact, Site
from commercial.models import Etape, LigneProposition, Opportunite, Prestation, Proposition
from droits.models import GroupeAuthentik
from integrations.execution import lancer, tester
from integrations.models import Integration, JournalSynchro, LienExterne
from integrations.registre import connecteur, est_actif

from integrations_pennylane import api, services
from integrations_pennylane.models import Document

JETON = "jeton-de-test-ne-doit-jamais-fuiter"
ENV = {"INTEGRATION_PENNYLANE_JETON": JETON}
BASE = "https://app.pennylane.com/api/external/v2/"


class Reponse(io.BytesIO):
    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False


class FauxPennylane:
    """Imite les quelques routes de l'API v2 utilisées par le connecteur."""

    def __init__(self):
        self.clients = {}
        self.devis = {}
        self.factures = {}
        self.appels = []
        self.suivant_id = 100
        self.erreurs = []  # [(code, corps, entetes)] renvoyées avant toute réponse normale

    def nouvel_id(self):
        self.suivant_id += 1
        return self.suivant_id

    def __call__(self, requete, timeout):
        url = urllib.parse.urlsplit(requete.full_url)
        chemin = url.path.split("/api/external/v2/")[1]
        params = dict(urllib.parse.parse_qsl(url.query))
        corps = json.loads(requete.data) if requete.data else None
        methode = requete.get_method()
        self.appels.append((methode, chemin, params, corps, dict(requete.header_items())))
        if self.erreurs:
            code, contenu, entetes = self.erreurs.pop(0)
            raise urllib.error.HTTPError(requete.full_url, code, "erreur", entetes or {},
                                         io.BytesIO(json.dumps(contenu).encode()))
        return Reponse(json.dumps(self.repondre(methode, chemin, params, corps)).encode())

    def page(self, elements, params):
        filtres = json.loads(params.get("filter", "[]"))
        for f in filtres:
            elements = [e for e in elements if str(e.get(f["field"])) == str(f["value"])]
        limite = int(params.get("limit", 20))
        debut = int(params.get("cursor") or 0)
        morceau = elements[debut:debut + limite]
        reste = debut + limite < len(elements)
        return {"items": morceau, "has_more": reste, "next_cursor": str(debut + limite) if reste else None}

    def repondre(self, methode, chemin, params, corps):
        if chemin == "me":
            return {"user": {"first_name": "Camille", "last_name": "Martin"}, "company": {"name": "EXEMPLE"}}
        if chemin == "customers":
            return self.page(list(self.clients.values()), params)
        if chemin in ("company_customers", "individual_customers") and methode == "POST":
            if any(c.get("external_reference") == corps.get("external_reference") for c in self.clients.values()):
                raise AssertionError("référence en double")
            c = {"id": self.nouvel_id(), "customer_type": "company" if chemin.startswith("company") else "individual",
                 **corps}
            self.clients[c["id"]] = c
            return c
        if chemin.startswith(("company_customers/", "individual_customers/")) and methode == "PUT":
            c = self.clients[int(chemin.split("/")[1])]
            c.update(corps)
            return c
        if chemin == "quotes" and methode == "POST":
            q = {"id": self.nouvel_id(), "quote_number": f"D-2027-{len(self.devis) + 1:03d}", "status": "pending",
                 "label": corps.get("pdf_invoice_subject", ""), "date": corps["date"], "deadline": corps["deadline"],
                 "customer": {"id": corps["customer_id"]}, "external_reference": corps.get("external_reference"),
                 "currency_amount_before_tax": "1000.00", "currency_amount": "1200.00",
                 "updated_at": "2027-01-15T10:00:00Z"}
            self.devis[q["id"]] = q
            return q
        if chemin == "quotes":
            return self.page(list(self.devis.values()), params)
        if chemin.startswith("quotes/"):
            return {**self.devis[int(chemin.split("/")[1])], "public_file_url": "https://app.pennylane.com/public/quote/pdf?x=1"}
        if chemin == "customer_invoices":
            return self.page(list(self.factures.values()), params)
        if chemin.startswith("customer_invoices/"):
            return {**self.factures[int(chemin.split("/")[1])], "public_file_url": "https://app.pennylane.com/public/invoice/pdf?x=2"}
        raise AssertionError(f"route inattendue {methode} {chemin}")


def facture(id_, client_id, statut="upcoming", reste="120.00", payee=False, numero=None):
    return {"id": id_, "invoice_number": numero or f"F2027-{id_}", "label": "Maintenance", "status": statut,
            "customer": {"id": client_id}, "date": "2027-01-10", "deadline": "2027-02-10",
            "currency_amount": "120.00", "currency_amount_before_tax": "100.00", "draft": False, "paid": payee,
            "remaining_amount_with_tax": "0.0" if payee else reste, "updated_at": "2027-01-10T08:00:00Z"}


@override_settings(INTEGRATIONS_SYNCHRO_EN_FOND=False)
class Base(TestCase):
    def setUp(self):
        env = mock.patch.dict(os.environ, ENV)
        env.start()
        self.addCleanup(env.stop)
        self.faux = FauxPennylane()
        patch = mock.patch("integrations_pennylane.api._ouvrir", self.faux)
        patch.start()
        self.addCleanup(patch.stop)
        attente = mock.patch("integrations_pennylane.api._attendre")
        self.attente = attente.start()
        self.addCleanup(attente.stop)
        Integration.objects.update_or_create(code="pennylane", defaults={"active": True})
        self.c = connecteur("pennylane")
        self.pro = Client.objects.create(nom="Menuiserie Duval", siren="123456789", email="compta@duval.fr",
                                         statut="client")
        Site.objects.create(client=self.pro, adresse="3 rue des Tilleuls", code_postal="26000", commune="Valence")
        self.part = Client.objects.create(nom="MARTIN Paul", categorie="particulier", statut="client")
        Site.objects.create(client=self.part, adresse="1 place Ronde", code_postal="26150",
                            commune="Die")

    def pennylane_client(self, **champs):
        c = {"id": self.faux.nouvel_id(), "customer_type": "company", "name": "X", "external_reference": "",
             "reg_no": None, "emails": [], **champs}
        self.faux.clients[c["id"]] = c
        return c


class Connecteur(Base):
    def test_declare_dans_la_marketplace(self):
        self.assertEqual(self.c.categorie, "Comptabilité")
        self.assertEqual(self.c.module, "commercial")
        self.assertEqual(self.c.variable_secret(self.c.secrets[0]), "INTEGRATION_PENNYLANE_JETON")
        self.assertEqual(self.c.fichier_coffre(self.c.secrets[0]), "psa-pennylane-jeton.txt")
        self.assertTrue(est_actif("pennylane"))

    def test_test_de_connexion(self):
        ok, message = tester(self.c)
        self.assertTrue(ok, message)
        self.assertIn("EXEMPLE", message)
        methode, chemin, _, _, entetes = self.faux.appels[0]
        self.assertEqual((methode, chemin), ("GET", "me"))
        self.assertEqual(entetes["Authorization"], f"Bearer {JETON}")

    def test_jeton_refuse(self):
        self.faux.erreurs.append((401, {"message": "Unauthorized"}, None))
        ok, message = tester(self.c)
        self.assertFalse(ok)
        self.assertIn("expiré ou révoqué", message)
        self.assertNotIn(JETON, message)

    def test_sans_jeton(self):
        with mock.patch.dict(os.environ, {"INTEGRATION_PENNYLANE_JETON": ""}):
            ok, message = tester(self.c)
        self.assertFalse(ok)
        self.assertIn("Jeton", message)

    def test_limite_429_puis_reussite(self):
        self.faux.erreurs.append((429, {"message": "Rate limit"}, {"retry-after": "2"}))
        self.assertTrue(tester(self.c)[0])
        self.attente.assert_called_once_with(2.0)


class Clients(Base):
    def test_rattachement_par_code_client_puis_siren(self):
        par_code = self.pennylane_client(name="Duval SARL", external_reference=self.part.code_client,
                                         customer_type="individual", first_name="Paul", last_name="Martin")
        par_siren = self.pennylane_client(name="Menuiserie Duval", reg_no="123456789")
        inconnu = self.pennylane_client(name="Boulangerie Inconnue")
        journal = lancer(self.c, "clients")
        self.assertEqual(journal.statut, "partiel" if journal.erreurs else "ok")
        self.assertEqual(journal.crees, 3)
        lien = lambda c: LienExterne.objects.get(integration="pennylane", id_externe=str(c["id"]))
        self.assertEqual(lien(par_code).client, self.part)
        self.assertEqual(lien(par_code).libelle, "MARTIN Paul")
        self.assertEqual(lien(par_siren).client, self.pro)
        self.assertIsNone(lien(inconnu).client)
        self.assertEqual(journal.ignores, 1)

    def test_pagination(self):
        for i in range(5):
            self.pennylane_client(name=f"Client {i}")
        with mock.patch.object(api, "LIMITE_PAGE", 2):
            self.c.synchroniser("clients", JournalSynchro(integration=self.c.integration))
        self.assertEqual(LienExterne.objects.filter(integration="pennylane").count(), 5)
        self.assertEqual(len([a for a in self.faux.appels if a[1] == "customers"]), 3)

    def test_envoi_cree_le_client_avec_le_code_client(self):
        lien, cree = services.pousser_client(self.c.api(), self.pro)
        self.assertTrue(cree)
        methode, chemin, _, corps, _ = self.faux.appels[-1]
        self.assertEqual((methode, chemin), ("POST", "company_customers"))
        self.assertEqual(corps["external_reference"], self.pro.code_client)
        self.assertEqual(corps["reg_no"], "123456789")
        self.assertEqual(corps["billing_address"], {"address": "3 rue des Tilleuls", "postal_code": "26000",
                                                    "city": "Valence", "country_alpha2": "FR"})
        self.assertEqual(lien.client, self.pro)

    def test_envoi_particulier(self):
        services.pousser_client(self.c.api(), self.part)
        methode, chemin, _, corps, _ = self.faux.appels[-1]
        self.assertEqual(chemin, "individual_customers")
        self.assertEqual((corps["first_name"], corps["last_name"]), ("Paul", "MARTIN"))
        self.assertNotIn("reg_no", corps)

    def test_envoi_met_a_jour_un_client_existant_sans_doublon(self):
        existant = self.pennylane_client(name="Duval", external_reference=self.pro.code_client)
        lien, cree = services.pousser_client(self.c.api(), self.pro)
        self.assertFalse(cree)
        self.assertEqual(lien.id_externe, str(existant["id"]))
        methode, chemin, _, corps, _ = self.faux.appels[-1]
        self.assertEqual((methode, chemin), ("PUT", f"company_customers/{existant['id']}"))
        self.assertNotIn("external_reference", corps)
        self.assertEqual(self.faux.clients[existant["id"]]["name"], "Menuiserie Duval")

    def test_adresse_obligatoire(self):
        sans = Client.objects.create(nom="Sans Adresse", statut="client")
        with self.assertRaisesMessage(services.ErreurConnecteur, "Adresse de facturation manquante"):
            services.pousser_client(self.c.api(), sans)

    def test_creation_refusee_si_reglage_desactive(self):
        with self.assertRaisesMessage(services.ErreurConnecteur, "n'existe pas dans Pennylane"):
            services.pousser_client(self.c.api(), self.pro, creer=False)


class Documents(Base):
    def setUp(self):
        super().setUp()
        self.cpl = self.pennylane_client(name="Menuiserie Duval", external_reference=self.pro.code_client)
        lancer(self.c, "clients")

    def test_lecture_des_factures_et_encours(self):
        self.faux.factures = {1: facture(1, self.cpl["id"], "late", "120.00"),
                              2: facture(2, self.cpl["id"], "paid", payee=True),
                              3: facture(3, 999999, "upcoming")}
        journal = lancer(self.c, "documents")
        self.assertEqual(journal.statut, "ok", journal.message)
        self.assertEqual(Document.objects.filter(genre="facture").count(), 3)
        f1 = Document.objects.get(pennylane_id=1)
        self.assertEqual((f1.client, f1.numero, f1.reste_ttc, f1.montant_ht), (self.pro, "F2027-1", Decimal("120.00"),
                                                                             Decimal("100.00")))
        self.assertTrue(f1.en_retard)
        self.assertIsNone(Document.objects.get(pennylane_id=3).client)
        self.assertEqual(services.encours(self.pro), (Decimal("120.00"), 1))
        # Facture supprimée dans Pennylane : retirée à la lecture suivante.
        del self.faux.factures[3]
        lancer(self.c, "documents")
        self.assertFalse(Document.objects.filter(pennylane_id=3).exists())


class Propositions(Base):
    def setUp(self):
        super().setUp()
        etape = Etape.objects.filter(nature="en_cours").first() or Etape.objects.first()
        self.affaire = Opportunite.objects.create(client=self.pro, intitule="Parc Mac", etape=etape)
        self.prop = Proposition.objects.create(opportunite=self.affaire, objet="Renouvellement du parc")
        heure = Prestation.objects.create(libelle="Intervention", prix_unitaire=Decimal("60"), unite="heure")
        LigneProposition.objects.create(proposition=self.prop, prestation=heure, libelle="Intervention sur site",
                                        quantite=Decimal("3"), prix_unitaire=Decimal("60"))
        LigneProposition.objects.create(proposition=self.prop, libelle="Supervision", quantite=1,
                                        prix_unitaire=Decimal("49.90"), recurrent=True)

    def test_proposition_vers_devis(self):
        document = services.envoyer_proposition(self.c.api(), self.prop)
        creation_client = [a for a in self.faux.appels if a[1] == "company_customers"]
        self.assertEqual(len(creation_client), 1)
        methode, chemin, _, corps, _ = self.faux.appels[-1]
        self.assertEqual((methode, chemin), ("POST", "quotes"))
        self.assertEqual(corps["external_reference"], self.prop.numero)
        self.assertEqual(corps["pdf_invoice_subject"], "Renouvellement du parc")
        self.assertEqual(corps["invoice_lines"][0], {"label": "Intervention sur site", "quantity": 3.0,
                                                     "raw_currency_unit_price": "60.00", "unit": "heure",
                                                     "vat_rate": "FR_200"})
        self.assertEqual(corps["invoice_lines"][1]["label"], "Supervision (mensuel)")
        self.assertEqual(corps["invoice_lines"][1]["unit"], "mois")
        self.assertEqual((document.proposition, document.client, document.numero), (self.prop, self.pro, "D-2027-001"))
        with self.assertRaisesMessage(services.ErreurConnecteur, "déjà dans Pennylane"):
            services.envoyer_proposition(self.c.api(), self.prop)

    def test_remise_dans_le_devis(self):
        ligne = self.prop.lignes.get(libelle="Supervision")
        ligne.remise = Decimal("12.5")
        ligne.save()
        services.envoyer_proposition(self.c.api(), self.prop)
        corps = self.faux.appels[-1][3]
        self.assertEqual(corps["invoice_lines"][1]["label"], "Supervision (mensuel) (remise 12,5 % sur 49,90 €)")
        self.assertEqual(corps["invoice_lines"][1]["raw_currency_unit_price"], "43.66")

    def test_devis_accepte_dans_pennylane(self):
        services.envoyer_proposition(self.c.api(), self.prop)
        self.prop.marquer(Proposition.Statut.ENVOYEE)
        for q in self.faux.devis.values():
            q["status"] = "accepted"
        journal = lancer(self.c, "documents")
        self.prop.refresh_from_db()
        self.assertEqual(self.prop.statut, Proposition.Statut.ACCEPTEE)
        self.assertTrue(any("passée" in d["texte"] for d in journal.details))

    def test_validite_depassee(self):
        Proposition.objects.filter(pk=self.prop.pk).update(validite=timezone.localdate() - timedelta(days=3))
        self.prop.refresh_from_db()
        services.envoyer_proposition(self.c.api(), self.prop)
        corps = self.faux.appels[-1][3]
        self.assertEqual(corps["deadline"], timezone.localdate().isoformat())


class Ecrans(Base):
    def setUp(self):
        super().setUp()
        self.camille = User.objects.create_user("camille", password="x", is_staff=True)
        GroupeAuthentik.objects.get_or_create(nom="Sales")[0].membres.add(self.camille)
        self.client.force_login(self.camille)
        etape = Etape.objects.first()
        affaire = Opportunite.objects.create(client=self.pro, intitule="Parc", etape=etape)
        self.prop = Proposition.objects.create(opportunite=affaire)
        LigneProposition.objects.create(proposition=self.prop, libelle="Audit", quantite=1, prix_unitaire=500)

    def test_bouton_devis_et_envoi(self):
        page = self.client.get(reverse("proposition", args=[self.prop.pk]))
        self.assertContains(page, "Devis Pennylane")
        reponse = self.client.post(reverse("pennylane_devis", args=[self.prop.pk]), follow=True)
        self.assertContains(reponse, "Devis créé dans Pennylane (D-2027-001)")
        self.assertContains(reponse, "Devis D-2027-001")
        self.assertTrue(JournalSynchro.objects.filter(action="envoi_devis", statut="ok").exists())

    def test_bouton_absent_si_desactive(self):
        Integration.objects.filter(code="pennylane").update(active=False)
        page = self.client.get(reverse("proposition", args=[self.prop.pk]))
        self.assertNotContains(page, "Devis Pennylane")
        self.assertEqual(self.client.get(reverse("pennylane_factures")).status_code, 404)

    def test_panneau_fiche_client_et_liste(self):
        cpl = self.pennylane_client(name="Duval", external_reference=self.pro.code_client)
        self.faux.factures = {7: facture(7, cpl["id"], "late", "240.00")}
        lancer(self.c, "clients")
        lancer(self.c, "documents")
        fiche = self.client.get(reverse("client", args=[self.pro.pk]))
        self.assertContains(fiche, "Facture F2027-7")
        self.assertContains(fiche, "1 en retard")
        liste = self.client.get(reverse("pennylane_factures") + "?vue=retard")
        self.assertContains(liste, "F2027-7")
        self.assertContains(liste, "Menuiserie Duval")
        pdf = self.client.get(reverse("pennylane_pdf", args=[Document.objects.get().pk]))
        self.assertEqual(pdf.status_code, 302)
        self.assertTrue(pdf["Location"].startswith("https://app.pennylane.com/public/invoice/pdf"))

    def test_rattachement_manuel(self):
        cpl = self.pennylane_client(name="Duval & fils")
        lancer(self.c, "clients")
        lien = LienExterne.objects.get(id_externe=str(cpl["id"]))
        self.assertContains(self.client.get(reverse("pennylane_clients")), "Duval &amp; fils")
        self.client.post(reverse("pennylane_rattacher", args=[lien.pk]), {"client": self.pro.pk})
        lien.refresh_from_db()
        self.assertEqual(lien.client, self.pro)

    def test_refuse_hors_module_commercial(self):
        autre = User.objects.create_user("jp", password="x", is_staff=True)
        self.client.force_login(autre)
        self.assertEqual(self.client.get(reverse("pennylane_factures")).status_code, 403)
        self.assertNotContains(self.client.get(reverse("client", args=[self.pro.pk])), "Facturation")

    def test_envoi_client_depuis_la_fiche(self):
        reponse = self.client.post(reverse("pennylane_envoyer_client", args=[self.pro.pk]),
                                   {"suivant": f"/clients/{self.pro.pk}/"}, follow=True)
        self.assertContains(reponse, f"référence {self.pro.code_client}")
        self.assertTrue(LienExterne.objects.filter(integration="pennylane", client=self.pro).exists())
