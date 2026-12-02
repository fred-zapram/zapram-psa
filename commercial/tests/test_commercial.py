from datetime import timedelta
from decimal import Decimal

from django.contrib.auth.models import User
from django.test import TestCase
from django.utils import timezone

from clients.models import Client
from commercial.models import (Activite, Etape, LigneProposition, Opportunite, Piste, Prestation,
                               Proposition)


def etape(nature="en_cours", n=0):
    return Etape.objects.filter(nature=nature)[n]


class ModeleTests(TestCase):
    def setUp(self):
        self.societe = Client.objects.create(nom="Garage des Alpes", statut="prospect")

    def test_etapes_par_defaut(self):
        self.assertEqual(list(Etape.objects.values_list("nom", flat=True)),
                         ["Découverte", "Qualification", "Proposition envoyée", "Négociation",
                          "Gagnée", "Perdue"])

    def test_valeur_et_ponderation(self):
        o = Opportunite.objects.create(client=self.societe, intitule="Réseau", etape=etape(n=1),
                                       montant_ht=1000, montant_mensuel=100)
        self.assertEqual(o.valeur, 2200)
        self.assertEqual(o.proba, 25)
        self.assertEqual(o.valeur_ponderee, Decimal("550"))
        o.probabilite = 50
        self.assertEqual(o.valeur_ponderee, Decimal("1100"))

    def test_gagnee_convertit_le_prospect_en_client(self):
        o = Opportunite.objects.create(client=self.societe, intitule="Réseau", etape=etape())
        o.changer_etape(etape("gagnee"))
        self.societe.refresh_from_db()
        self.assertEqual(self.societe.statut, "client")
        self.assertEqual(o.close_le, timezone.localdate())
        self.assertEqual(o.proba, 100)

    def test_perdue_ne_change_pas_la_societe_et_rouvrir_efface_la_cloture(self):
        o = Opportunite.objects.create(client=self.societe, intitule="Réseau", etape=etape())
        o.changer_etape(etape("perdue"))
        self.societe.refresh_from_db()
        self.assertEqual(self.societe.statut, "prospect")
        o.changer_etape(etape())
        self.assertIsNone(o.close_le)

    def test_endormie(self):
        o = Opportunite.objects.create(client=self.societe, intitule="Réseau", etape=etape())
        self.assertTrue(o.est_endormie)
        a = Activite.objects.create(opportunite=o, objet="Rappeler")
        self.assertFalse(o.est_endormie)
        self.assertEqual(a.client, self.societe)
        a.fait = True
        a.save()
        self.assertIsNotNone(a.fait_le)
        self.assertTrue(o.est_endormie)

    def test_conversion_d_une_piste(self):
        p = Piste.objects.create(nom="Sauvegarde", societe="Cabinet Perrin", contact_nom="Luc Perrin",
                                 email="luc@perrin.example", source="recommandation")
        Activite.objects.create(piste=p, objet="Premier appel")
        o = p.convertir()
        self.assertEqual(o.client.nom, "Cabinet Perrin")
        self.assertEqual(o.client.statut, "prospect")
        self.assertEqual(o.client.source, "recommandation")
        self.assertEqual(str(o.contact), "Luc Perrin")
        self.assertEqual(o.etape, etape())
        self.assertEqual(o.piste, p)
        self.assertEqual(p.statut, "qualifiee")
        self.assertFalse(p.est_ouverte)
        self.assertEqual(o.client.activites.count(), 1)

    def test_conversion_sur_une_fiche_existante(self):
        self.societe.statut = "suspect"
        self.societe.save()
        p = Piste.objects.create(nom="Téléphonie", client=self.societe)
        o = p.convertir()
        self.societe.refresh_from_db()
        self.assertEqual(o.client, self.societe)
        self.assertEqual(self.societe.statut, "prospect")
        self.assertEqual(Client.objects.count(), 1)

    def test_proposition_numero_totaux_et_relance(self):
        o = Opportunite.objects.create(client=self.societe, intitule="Réseau", etape=etape())
        p = Proposition.objects.create(opportunite=o)
        annee = timezone.localdate().year
        self.assertEqual(p.numero, f"P{annee}-001")
        self.assertEqual(p.validite, timezone.localdate() + timedelta(days=30))
        LigneProposition.objects.create(proposition=p, libelle="Audit", quantite=1, prix_unitaire=650)
        LigneProposition.objects.create(proposition=p, libelle="Maintenance", quantite=5,
                                        prix_unitaire=39, recurrent=True)
        self.assertEqual(p.total_ponctuel, Decimal("650.00"))
        self.assertEqual(p.total_mensuel, Decimal("195.00"))
        p.marquer("envoyee")
        relance = o.activites.get()
        self.assertEqual(relance.echeance, timezone.localdate() + timedelta(days=10))
        o.refresh_from_db()
        self.assertEqual((o.montant_ht, o.montant_mensuel), (Decimal("650.00"), Decimal("195.00")))
        p2 = Proposition.objects.create(opportunite=o)
        self.assertEqual((p2.numero, p2.version), (f"P{annee}-002", 2))


class MontantDepuisPropositionTests(TestCase):
    """Le montant de l'affaire suit la proposition dès qu'elle a des lignes."""

    def setUp(self):
        societe = Client.objects.create(nom="Garage des Alpes", statut="prospect")
        self.o = Opportunite.objects.create(client=societe, intitule="Réseau", etape=etape(),
                                            montant_ht=5000, montant_mensuel=20)

    def montants(self):
        self.o.refresh_from_db()
        return self.o.montant_ht, self.o.montant_mensuel

    def test_sans_proposition_le_montant_saisi_reste(self):
        Proposition.objects.create(opportunite=self.o)  # vide : ne compte pas
        self.assertEqual(self.montants(), (Decimal("5000"), Decimal("20")))

    def test_brouillon_puis_modifications(self):
        p = Proposition.objects.create(opportunite=self.o)
        audit = LigneProposition.objects.create(proposition=p, libelle="Audit", quantite=1, prix_unitaire=650)
        self.assertEqual(self.montants(), (Decimal("650.00"), Decimal("0")))
        maint = LigneProposition.objects.create(proposition=p, libelle="Maintenance", quantite=5,
                                                prix_unitaire=39, recurrent=True)
        self.assertEqual(self.montants(), (Decimal("650.00"), Decimal("195.00")))
        audit.quantite = 2
        audit.save()
        maint.delete()
        self.assertEqual(self.montants(), (Decimal("1300.00"), Decimal("0")))

    def test_remise_sur_une_ligne(self):
        p = Proposition.objects.create(opportunite=self.o)
        audit = LigneProposition.objects.create(proposition=p, libelle="Audit", quantite=2, prix_unitaire=650,
                                                remise=10)
        self.assertEqual(audit.total, Decimal("1170.00"))
        self.assertEqual(self.montants()[0], Decimal("1170.00"))
        audit.remise = 0
        audit.save()
        self.assertEqual(self.montants()[0], Decimal("1300.00"))

    def test_derniere_version_puis_acceptee_puis_refus(self):
        v1 = Proposition.objects.create(opportunite=self.o)
        LigneProposition.objects.create(proposition=v1, libelle="Audit", quantite=1, prix_unitaire=650)
        v2 = Proposition.objects.create(opportunite=self.o)
        LigneProposition.objects.create(proposition=v2, libelle="Audit", quantite=1, prix_unitaire=600)
        self.assertEqual(self.o.proposition_de_reference, v2)
        self.assertEqual(self.montants()[0], Decimal("600.00"))
        v1.marquer("acceptee")
        self.assertEqual(self.montants()[0], Decimal("650.00"))
        v1.marquer("refusee")
        self.assertEqual(self.montants()[0], Decimal("600.00"))
        v2.marquer("refusee")  # plus aucune retenue : on garde le dernier montant
        self.assertEqual(self.montants()[0], Decimal("600.00"))

    def test_suppression_de_l_affaire(self):
        p = Proposition.objects.create(opportunite=self.o)
        LigneProposition.objects.create(proposition=p, libelle="Audit", quantite=1, prix_unitaire=650)
        self.o.delete()
        self.assertFalse(Opportunite.objects.exists())


class EcransCommerciauxTests(TestCase):
    def setUp(self):
        self.camille = User.objects.create_user("camille", password="x", is_staff=True, is_superuser=True)
        self.client.force_login(self.camille)
        self.societe = Client.objects.create(nom="Garage des Alpes", statut="prospect")
        self.o = Opportunite.objects.create(client=self.societe, intitule="Réseau", etape=etape(),
                                            montant_ht=1000)

    def test_pages(self):
        piste = Piste.objects.create(nom="Demande")
        prop = Proposition.objects.create(opportunite=self.o)
        a = Activite.objects.create(opportunite=self.o, objet="Rappeler")
        for url in ["/pipeline/", "/affaires/nouvelle/", f"/affaires/{self.o.pk}/",
                    f"/affaires/{self.o.pk}/modifier/", f"/affaires/{self.o.pk}/perdue/",
                    f"/affaires/{self.o.pk}/proposition/", "/pistes/", "/pistes/nouvelle/",
                    f"/pistes/{piste.pk}/", f"/pistes/{piste.pk}/modifier/", "/propositions/",
                    f"/propositions/{prop.pk}/", f"/propositions/{prop.pk}/modifier/",
                    "/relances/", "/relances/nouvelle/", f"/relances/{a.pk}/"]:
            with self.subTest(url=url):
                self.assertEqual(self.client.get(url).status_code, 200)

    def test_glisser_deposer(self):
        r = self.client.post(f"/affaires/{self.o.pk}/etape/", {"etape": etape(n=2).pk, "ordre": f"[{self.o.pk}]"},
                             HTTP_X_REQUESTED_WITH="fetch")
        self.assertEqual(r.json(), {"ok": True})
        self.o.refresh_from_db()
        self.assertEqual(self.o.etape.nom, "Proposition envoyée")

    def test_glisser_vers_gagnee(self):
        r = self.client.post(f"/affaires/{self.o.pk}/etape/", {"etape": etape("gagnee").pk},
                             HTTP_X_REQUESTED_WITH="fetch")
        self.assertEqual(r.json(), {"aller": f"/affaires/{self.o.pk}/"})
        self.societe.refresh_from_db()
        self.assertEqual(self.societe.statut, "client")
        self.assertContains(self.client.get(f"/affaires/{self.o.pk}/"), "Créer le contrat pré-rempli")

    def test_perdue_exige_un_motif(self):
        r = self.client.post(f"/affaires/{self.o.pk}/etape/", {"etape": etape("perdue").pk})
        self.assertRedirects(r, f"/affaires/{self.o.pk}/perdue/")
        self.o.refresh_from_db()
        self.assertEqual(self.o.etape.nature, "en_cours")
        self.client.post(f"/affaires/{self.o.pk}/perdue/", {"motif_perte": "Prix trop élevé"})
        self.o.refresh_from_db()
        self.assertEqual((self.o.etape.nature, self.o.motif_perte), ("perdue", "Prix trop élevé"))

    def test_creer_une_proposition_depuis_le_catalogue(self):
        presta = Prestation.objects.create(libelle="Maintenance", prix_unitaire=39, recurrent=True)
        r = self.client.post(f"/affaires/{self.o.pk}/proposition/", {
            "objet": "Réseau", "validite": "", "conditions": "",
            "lignes-TOTAL_FORMS": "2", "lignes-INITIAL_FORMS": "0",
            "lignes-0-prestation": presta.pk, "lignes-0-libelle": "", "lignes-0-quantite": "5",
            "lignes-0-prix_unitaire": "", "lignes-0-remise": "0",
            "lignes-1-prestation": "", "lignes-1-libelle": "Câblage", "lignes-1-quantite": "1",
            "lignes-1-prix_unitaire": "500", "lignes-1-remise": "20",
        })
        prop = Proposition.objects.get()
        self.assertRedirects(r, f"/propositions/{prop.pk}/")
        self.assertEqual((prop.total_ponctuel, prop.total_mensuel), (Decimal("400.00"), Decimal("195.00")))
        self.o.refresh_from_db()
        self.assertEqual((self.o.montant_ht, self.o.montant_mensuel), (Decimal("400.00"), Decimal("195.00")))
        r = self.client.get("/pipeline/")
        self.assertContains(r, f"montant d'après le devis </span>{prop.numero}")
        self.assertEqual(r.context["colonnes"][0]["valeur"], Decimal("400") + 12 * Decimal("195"))
        form = self.client.get(f"/affaires/{self.o.pk}/modifier/").context["form"]
        self.assertTrue(form.fields["montant_ht"].disabled)
        self.client.post(f"/affaires/{self.o.pk}/modifier/", {
            "client": self.societe.pk, "intitule": "Réseau", "etape": self.o.etape_id,
            "montant_ht": "9999", "montant_mensuel": "0", "responsable": self.camille.pk})
        self.o.refresh_from_db()
        self.assertEqual(self.o.montant_ht, Decimal("400.00"))

    def test_cycle_de_la_proposition(self):
        prop = Proposition.objects.create(opportunite=self.o)
        r = self.client.post(f"/propositions/{prop.pk}/statut/", {"statut": "envoyee"}, follow=True)
        self.assertContains(r, "Ajouter au moins une ligne")
        LigneProposition.objects.create(proposition=prop, libelle="Audit", quantite=1, prix_unitaire=650)
        self.client.post(f"/propositions/{prop.pk}/statut/", {"statut": "envoyee"})
        self.o.refresh_from_db()
        self.assertEqual(self.o.etape.nom, "Proposition envoyée")
        self.assertEqual(self.client.get(f"/propositions/{prop.pk}/modifier/").status_code, 302)
        self.client.post(f"/propositions/{prop.pk}/statut/", {"statut": "acceptee"})
        self.o.refresh_from_db()
        self.societe.refresh_from_db()
        self.assertEqual((self.o.etape.nature, self.societe.statut), ("gagnee", "client"))
        r = self.client.get(f"/contrats/nouveau/?opportunite={self.o.pk}")
        self.assertEqual(r.context["form"].initial["montant_ht"], Decimal("650.00"))

    def test_nouvelle_version(self):
        prop = Proposition.objects.create(opportunite=self.o, objet="Réseau")
        LigneProposition.objects.create(proposition=prop, libelle="Audit", quantite=1, prix_unitaire=650)
        self.client.post(f"/propositions/{prop.pk}/nouvelle-version/")
        v2 = Proposition.objects.exclude(pk=prop.pk).get()
        self.assertEqual((v2.version, v2.statut, v2.lignes.count()), (2, "brouillon", 1))

    def test_relances(self):
        self.client.post("/relances/ajouter/", {"type": "appel", "objet": "Rappeler Paul",
                                               "echeance": "2026-12-01", "opportunite": self.o.pk,
                                               "suivant": f"/affaires/{self.o.pk}/"})
        a = Activite.objects.get()
        self.assertEqual((a.client, a.responsable), (self.societe, self.camille))
        self.client.post(f"/relances/{a.pk}/basculer/")
        a.refresh_from_db()
        self.assertTrue(a.fait)

    def test_convertir_une_piste(self):
        piste = Piste.objects.create(nom="Sauvegarde", societe="Cabinet Perrin")
        r = self.client.post(f"/pistes/{piste.pk}/convertir/")
        o = Opportunite.objects.get(piste=piste)
        self.assertRedirects(r, f"/affaires/{o.pk}/")
        self.assertEqual(o.responsable, self.camille)
