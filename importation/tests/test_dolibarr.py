"""Reprise Dolibarr : données fictives au format de l'API REST de Dolibarr."""
import io
import json
import tempfile
import urllib.error
from datetime import date
from decimal import Decimal
from pathlib import Path

from django.core.management import CommandError, call_command
from django.test import TestCase, override_settings

from catalogue.models import Article
from clients.models import Client, Contact, Contrat
from importation import dolibarr
from importation.models import ObjetRepris
from parc.models import Appareil

ACTIVE = override_settings(PSA_OPTIONS=frozenset({"reprise_dolibarr"}))


def ts(jour):
    """Horodatage Unix de midi UTC, comme l'API en renvoie."""
    from datetime import datetime, timezone
    return int(datetime(jour.year, jour.month, jour.day, 12, tzinfo=timezone.utc).timestamp())


DONNEES = {
    "produits": [
        {"id": "1", "ref": "ASSIST", "label": "Assistance à distance", "type": "1", "price": "60.00000000",
         "duration_value": "1", "duration_unit": "h",
         "tva_tx": "20.000", "status": "1", "barcode": None},
        {"id": "2", "ref": "MBA13", "label": "MacBook Air 13", "type": "0", "price": "1399", "cost_price": "1149",
         "tva_tx": "20", "status": "0", "barcode": "0195949000000"},
    ],
    "tiers": [
        {"id": "10", "name": "Menuiserie Duval", "client": "1", "status": "1", "code_client": "CU2001-0010",
         "typent_code": "TE_SMALL", "idprof1": "", "idprof2": "123 456 789 00012", "email": "contact@duval.example",
         "phone": "04 00 00 00 00", "address": "12 rue des Artisans", "zip": "26000", "town": "Valence",
         "note_public": "<p>Client depuis 2020</p>", "note_private": "Paie à 45 jours"},
        {"id": "11", "name": "DURAND Marie", "client": "2", "status": "1", "code_client": "CU2001-0011",
         "typent_code": "TE_PRIVATE", "email": "pas-une-adresse"},
        {"id": "12", "name": "Grossiste Exemple", "client": "0", "fournisseur": "1"},
        {"id": "13", "name": "Ancienne Boulangerie", "client": "1", "status": "0", "code_client": ""},
    ],
    "contacts": [
        {"id": "100", "socid": "10", "firstname": "Sophie", "lastname": "Duval", "poste": "Gérante",
         "email": "sophie@duval.example", "phone_mobile": "06 00 00 00 01", "statut": "1"},
        {"id": "101", "socid": "10", "firstname": "Paul", "lastname": "Martin", "statut": "0"},
        {"id": "102", "socid": "12", "lastname": "Vendeur"},
        {"id": "103", "socid": None, "lastname": "Orphelin"},
    ],
    "contrats": [
        {"id": "50", "socid": "10", "ref": "CT2401-0001", "date_contrat": ts(date(2024, 1, 5)), "lines": [
            {"product_label": "Maintenance poste", "qty": "4", "total_ht": "160", "statut": "4",
             "date_start": ts(date(2024, 1, 1)), "date_end": None},
            {"description": "<p>Sauvegarde en ligne</p>", "qty": "1", "total_ht": "30", "statut": "4",
             "date_start": ts(date(2024, 2, 1)), "date_end": ts(date(2025, 1, 31))},
        ]},
        {"id": "51", "socid": "13", "ref": "CT2201-0002", "date_contrat": ts(date(2022, 1, 1)), "lines": [
            {"label": "Forfait", "qty": "1", "total_ht": "100", "statut": "5",
             "date_start": ts(date(2022, 1, 1)), "date_end": ts(date(2022, 12, 31))}]},
        {"id": "52", "socid": "99", "ref": "CT-ORPHELIN", "lines": []},
        {"id": "53", "socid": "10", "ref": "(PROV53)", "statut": "0", "lines": []},
    ],
}

PARC = ("tiers;type;nom;modèle;numéro de série;utilisateur\n"
        "10;Mac;MAC-SOPHIE;MacBook Air;C02XYZ;Sophie\n"
        "CU2001-0010;Imprimante;Imprimante accueil;;;\n"
        "999;PC;Inconnu;;SER1;\n").encode()


class SourceMemoire:
    def __init__(self, donnees):
        self.donnees = donnees

    def lister(self, ressource):
        return json.loads(json.dumps(self.donnees.get(ressource, [])))


class ConversionsTests(TestCase):
    def test_tiers(self):
        client, site = dolibarr.valeurs_client(DONNEES["tiers"][0])
        self.assertEqual((client["statut"], client["categorie"], client["siren"]), ("client", "tpe", "123456789"))
        self.assertEqual(client["notes"], "Client depuis 2020")
        self.assertEqual(site, {"adresse": "12 rue des Artisans", "code_postal": "26000", "commune": "Valence"})
        particulier, _ = dolibarr.valeurs_client(DONNEES["tiers"][1])
        self.assertEqual((particulier["statut"], particulier["categorie"], particulier["email"]),
                         ("prospect", "particulier", ""))
        ancien, _ = dolibarr.valeurs_client(DONNEES["tiers"][3])
        self.assertEqual((ancien["statut"], ancien["reference_externe"]), ("ancien", "DOLI-13"))

    def test_produit(self):
        v = dolibarr.valeurs_article(DONNEES["produits"][1])
        self.assertEqual((v["type"], v["prix_vente_ht"], v["prix_achat_ht"], v["ean"], v["actif"]),
                         ("produit", Decimal("1399.00"), Decimal("1149.00"), "0195949000000", False))
        self.assertEqual(dolibarr.valeurs_article(DONNEES["produits"][0])["unite"], "heure")

    def test_contrat(self):
        v, services = dolibarr.valeurs_contrat(DONNEES["contrats"][0], "maintenance")
        self.assertEqual((v["debut"], v["fin"], v["montant_ht"]), (date(2024, 1, 1), None, Decimal("190.00")))
        self.assertEqual(services, [("Maintenance poste", 4, ""), ("Sauvegarde en ligne", 1, "")])
        clos, _ = dolibarr.valeurs_contrat(DONNEES["contrats"][1], "forfait")
        self.assertEqual((clos["fin"], clos["montant_ht"]), (date(2022, 12, 31), None))

    def test_date_ouverture_prevue(self):
        v, _ = dolibarr.valeurs_contrat({"lines": [{"date_ouverture_prevue": ts(date(2023, 5, 2))}]}, "regie")
        self.assertEqual(v["debut"], date(2023, 5, 2))

    def test_dates(self):
        self.assertIsNone(dolibarr._date(""))
        self.assertEqual(dolibarr._date("2024-03-01 00:00:00"), date(2024, 3, 1))


@ACTIVE
class RepriseTests(TestCase):
    def reprendre(self, donnees=DONNEES, appliquer=True, parc=None, **options):
        return dolibarr.Reprise(SourceMemoire(donnees), **options).lancer(appliquer=appliquer, parc=parc)

    def test_essai_a_blanc_n_ecrit_rien(self):
        articles = Article.objects.count()
        rapport = self.reprendre(appliquer=False)
        self.assertEqual(rapport.comptes["tiers"]["crees"], 3)
        self.assertEqual((Client.objects.count(), Article.objects.count(), ObjetRepris.objects.count()),
                         (0, articles, 0))

    def test_reprise_complete(self):
        rapport = self.reprendre(parc=dolibarr.lire_parc(PARC))
        duval = Client.objects.get(reference_externe="CU2001-0010")
        self.assertEqual((duval.statut, duval.siren, duval.note_privee), ("client", "123456789", "Paie à 45 jours"))
        self.assertEqual(duval.sites.get().commune, "Valence")
        self.assertEqual(duval.code_client, "CU2001-0010")  # code Dolibarr gardé
        self.assertEqual(duval.dossier_nextcloud, "EXEMPLE/CLIENTS/CU2001-0010/")
        self.assertEqual(Client.objects.create(nom="Nouveau").code_client[7:], "0013")  # après 0010, 0011 gardés et 0012 attribué
        self.assertEqual(Client.objects.get(nom="DURAND Marie").type, Client.Type.PARTICULIER)
        self.assertFalse(Client.objects.filter(nom="Grossiste Exemple").exists())
        self.assertEqual(sorted(c.nom for c in duval.contacts.all()), ["Duval", "Martin"])
        self.assertTrue(Contact.objects.get(nom="Martin").parti)
        self.assertEqual(rapport.comptes["contacts"]["ignores"], 2)
        contrat = duval.contrats.get()
        self.assertEqual((contrat.type, contrat.debut, contrat.fin, contrat.intitule),
                         ("maintenance", date(2024, 1, 1), None, "CT2401-0001"))
        self.assertEqual(contrat.services_couverts.count(), 2)
        self.assertEqual(Contrat.objects.count(), 2)
        self.assertEqual(rapport.comptes["contrats"]["ignores"], 2)  # sans client repris, brouillon
        self.assertEqual(Article.objects.get(reference="ASSIST").type, "service")
        self.assertEqual(set(duval.parc.values_list("nom", flat=True)), {"MAC-SOPHIE", "Imprimante accueil"})
        self.assertEqual(duval.parc.get(nom="MAC-SOPHIE").type, "ordinateur")
        self.assertEqual(rapport.comptes["parc"]["ignores"], 1)

    def test_relancer_ne_double_rien_et_complete(self):
        self.reprendre(parc=dolibarr.lire_parc(PARC))
        articles = Article.objects.count()
        duval = Client.objects.get(reference_externe="CU2001-0010")
        duval.telephone = ""
        duval.email = "autre@duval.example"
        duval.save()
        rapport = self.reprendre(parc=dolibarr.lire_parc(PARC))
        self.assertEqual((Client.objects.count(), Contact.objects.count(), Contrat.objects.count(),
                          Article.objects.count(), Appareil.objects.count()), (3, 2, 2, articles, 2))
        self.assertEqual(rapport.comptes["tiers"]["crees"], 0)
        duval.refresh_from_db()
        self.assertEqual((duval.telephone, duval.email), ("04 00 00 00 00", "autre@duval.example"))
        self.reprendre(mettre_a_jour=True)
        duval.refresh_from_db()
        self.assertEqual(duval.email, "contact@duval.example")

    def test_fiche_existante_retrouvee_par_siren(self):
        existant = Client.objects.create(nom="Duval SARL", siren="123456789")
        self.reprendre()
        self.assertEqual(Client.objects.filter(siren="123456789").count(), 1)
        existant.refresh_from_db()
        self.assertEqual((existant.nom, existant.reference_externe), ("Duval SARL", "CU2001-0010"))

    def test_homonymes_restent_distincts(self):
        donnees = {"tiers": [{"id": "1", "name": "Cabinet Exemple", "client": "1"},
                             {"id": "2", "name": "Cabinet Exemple", "client": "1"}]}
        self.reprendre(donnees)
        self.assertEqual(Client.objects.filter(nom="Cabinet Exemple").count(), 2)

    def test_une_fiche_fautive_n_arrete_pas_les_autres(self):
        donnees = {"contrats": [], "tiers": [
            {"id": "1", "name": "Exemple", "client": "1"},
            {"id": "2", "name": "Autre", "client": "1", "typent_code": "TE_PRIVATE", "idprof1": "123456789"}]}
        rapport = self.reprendre(donnees)
        self.assertEqual(rapport.comptes["tiers"]["crees"], 2)
        self.assertEqual(Client.objects.get(nom="Autre").siren, "")  # SIREN écarté pour un particulier

    def test_codes_clients(self):
        Client.objects.create(nom="Déjà là", code_client="CU2001-0011")
        donnees = {"tiers": DONNEES["tiers"] + [{"id": "14", "name": "Format libre", "client": "1",
                                                  "code_client": "C00042"}]}
        rapport = self.reprendre(donnees)
        self.assertEqual(Client.objects.get(nom="Menuiserie Duval").code_client, "CU2001-0010")
        marie = Client.objects.get(nom="DURAND Marie")
        self.assertNotEqual(marie.code_client, "CU2001-0011")
        self.assertEqual(marie.reference_externe, "CU2001-0011")
        self.assertEqual(Client.objects.get(nom="Format libre").reference_externe, "C00042")
        self.assertTrue(any("déjà pris" in m for m in rapport.messages))
        self.assertTrue(any("hors format" in m for m in rapport.messages))

    def test_nouveaux_codes(self):
        self.reprendre(nouveaux_codes=True)
        duval = Client.objects.get(nom="Menuiserie Duval")
        self.assertNotEqual(duval.code_client, "CU2001-0010")
        self.assertEqual(duval.reference_externe, "CU2001-0010")

    def test_rapport_csv(self):
        texte = self.reprendre(appliquer=False).csv()
        self.assertTrue(texte.startswith("\ufeffressource;identifiant Dolibarr;action"))
        self.assertIn("tiers;10;crees;CU2001-0010 Menuiserie Duval;", texte)
        self.assertIn("tiers;12;ignores;Grossiste Exemple;fournisseur seul", texte)

    def test_sans_prospects(self):
        self.reprendre(prospects=False)
        self.assertFalse(Client.objects.filter(nom="DURAND Marie").exists())


class FausseReponse(io.BytesIO):
    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False


class SourceApiTests(TestCase):
    def test_pagination_cle_et_404(self):
        appels = []

        def ouvrir(req, timeout):
            appels.append(req)
            page = int(req.full_url.split("page=")[1].split("&")[0])
            if page == 0:
                return FausseReponse(json.dumps([{"id": str(i)} for i in range(dolibarr.PAR_PAGE)]).encode())
            raise urllib.error.HTTPError(req.full_url, 404, "Not found", {}, None)

        source = dolibarr.SourceApi("https://erp.exemple.fr/", "cle-fictive", ouvrir=ouvrir)
        self.assertEqual(len(source.lister("tiers")), dolibarr.PAR_PAGE)
        self.assertEqual(len(appels), 2)
        self.assertTrue(appels[0].full_url.startswith("https://erp.exemple.fr/api/index.php/thirdparties?"))
        self.assertEqual(appels[0].get_header("Dolapikey"), "cle-fictive")
        self.assertEqual(appels[0].get_method(), "GET")

    def test_refus_et_https(self):
        def refuse(req, timeout):
            raise urllib.error.HTTPError(req.full_url, 401, "Unauthorized", {}, None)

        with self.assertRaisesMessage(dolibarr.ErreurDolibarr, "refuse la clé"):
            dolibarr.SourceApi("https://erp.exemple.fr", "x", ouvrir=refuse).lister("contacts")
        with self.assertRaises(dolibarr.ErreurDolibarr):
            dolibarr.SourceApi("http://erp.exemple.fr", "x")
        with self.assertRaises(dolibarr.ErreurDolibarr):
            dolibarr.SourceApi("https://erp.exemple.fr", "")


class CommandeTests(TestCase):
    def test_option_desactivee(self):
        with self.assertRaisesMessage(CommandError, "PSA_OPTIONS"):
            call_command("dolibarr_reprendre", "--dossier", "/tmp", stdout=io.StringIO())

    @ACTIVE
    def test_export_puis_essai_puis_reprise(self):
        with tempfile.TemporaryDirectory() as dossier:
            comptes = dolibarr.exporter(SourceMemoire(DONNEES), dossier)
            self.assertEqual(comptes["tiers"], 4)
            Path(dossier, "parc.csv").write_bytes(PARC)
            sortie = io.StringIO()
            call_command("dolibarr_reprendre", "--dossier", dossier, "--parc", f"{dossier}/parc.csv",
                         "--rapport", f"{dossier}/rapport.csv", stdout=sortie)
            self.assertIn("Menuiserie Duval", Path(dossier, "rapport.csv").read_text(encoding="utf-8"))
            self.assertIn("Essai à blanc", sortie.getvalue())
            self.assertIn("tiers : 3 créés, 1 ignorés", sortie.getvalue())
            self.assertEqual(Client.objects.count(), 0)
            call_command("dolibarr_reprendre", "--dossier", dossier, "--appliquer", "--type-contrat", "forfait",
                         stdout=io.StringIO())
            self.assertEqual(Client.objects.count(), 3)
            self.assertEqual(set(Contrat.objects.values_list("type", flat=True)), {"forfait"})
