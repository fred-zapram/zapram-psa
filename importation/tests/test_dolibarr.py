"""Reprise Dolibarr : données fictives au format de l'API REST de Dolibarr."""
import io
import json
import tempfile
import urllib.error
from datetime import date, datetime
from decimal import Decimal
from pathlib import Path
from unittest import mock

from django.core.management import CommandError, call_command
from django.test import TestCase
from django.utils import timezone

from catalogue.models import Article
from clients.models import Client, Contact, Contrat
from importation import dolibarr
from parc.models import ServiceCouvert


def horodatage(jour):
    return int(timezone.make_aware(datetime(jour.year, jour.month, jour.day)).timestamp())


TIERS = [
    {"id": "1", "name": "Menuiserie Duval", "client": "1", "fournisseur": "0", "status": "1",
     "code_client": "CU2103-0007", "typent_code": "TE_SMALL", "idprof1": "123 456 789",
     "idprof2": "12345678900012", "email": "contact@duval.exemple.fr", "phone": "04 00 00 00 01",
     "address": "12 rue des Artisans\nZone artisanale", "zip": "26000", "town": "Valence",
     "note_public": "<p>Client fidèle&nbsp;depuis 2021</p>", "note_private": "Paie à 45 jours"},
    {"id": "2", "name": "DURAND Marie", "client": "2", "status": "1", "code_client": "CU2201-0012",
     "typent_code": "TE_PRIVATE", "idprof1": "", "email": "pas-une-adresse", "town": "Vannes"},
    {"id": "3", "name": "Cabinet Fermé", "client": "3", "status": "0", "code_client": "C-0099",
     "typent_code": "TE_MEDIUM"},
    {"id": "4", "name": "Grossiste Exemple", "client": "0", "fournisseur": "1", "code_client": ""},
]
CONTACTS = [
    {"id": "10", "socid": "1", "lastname": "Duval", "firstname": "Sophie", "poste": "Gérante",
     "email": "Sophie@duval.exemple.fr", "phone_pro": "04 00 00 00 02", "phone_mobile": "06 00 00 00 03",
     "statut": "1"},
    {"id": "11", "socid": "1", "lastname": "Martin", "firstname": "Paul", "statut": "0"},
    {"id": "12", "socid": "4", "lastname": "Vendeur", "firstname": "Jean"},
    {"id": "13", "socid": None, "lastname": "Orphelin"},
]
CONTRATS = [
    {"id": "20", "ref": "CT2301-0001", "socid": "1", "statut": "1", "ref_customer": "Infogérance",
     "date_contrat": horodatage(date(2023, 1, 1)),
     "lines": [
         {"id": "1", "product_ref": "SUP-POSTE", "product_label": "Supervision poste", "qty": "8",
          "total_ht": "240.00", "statut": "4", "date_start": horodatage(date(2023, 1, 15)), "date_end": ""},
         {"id": "2", "product_ref": "SAUV", "label": "Sauvegarde", "qty": "1", "total_ht": "30",
          "statut": "5", "date_ouverture_prevue": horodatage(date(2023, 2, 1)),
          "date_fin_validite": horodatage(date(2024, 1, 31))},
     ]},
    {"id": "21", "ref": "CT2301-0002", "socid": "1", "statut": "0", "lines": []},
    {"id": "22", "ref": "CT2302-0003", "socid": "4", "statut": "1", "lines": []},
    {"id": "23", "ref": "CT2303-0004", "socid": "2", "statut": "1", "lines": []},
]
PRODUITS = [
    {"id": "30", "ref": "ASSIST-DIST", "label": "Assistance à distance", "type": "1", "price": "60.00000000",
     "tva_tx": "20.000", "status": "1", "duration_unit": "h", "description": "Au quart d'heure"},
    {"id": "31", "ref": "MBA13", "label": "MacBook Air 13", "type": "0", "price": "1399", "cost_price": "1149",
     "tva_tx": "20", "status": "0", "barcode": "0195949000000"},
]


def dossier_de_reprise(racine, **remplacements):
    donnees = {"thirdparties": TIERS, "contacts": CONTACTS, "contracts": CONTRATS, "products": PRODUITS}
    donnees.update(remplacements)
    for ressource, fiches in donnees.items():
        (Path(racine) / f"{ressource}.json").write_text(json.dumps(fiches), encoding="utf-8")
    return dolibarr.SourceDossier(racine)


class ConversionsTests(TestCase):
    def test_dates(self):
        self.assertEqual(dolibarr._date(horodatage(date(2023, 1, 15))), date(2023, 1, 15))
        self.assertEqual(dolibarr._date(str(horodatage(date(2023, 1, 15)))), date(2023, 1, 15))
        self.assertEqual(dolibarr._date("2024-03-02 00:00:00"), date(2024, 3, 2))
        for vide in (None, "", 0, "0", "pas une date"):
            self.assertIsNone(dolibarr._date(vide))

    def test_siren_depuis_siret(self):
        self.assertEqual(dolibarr._siren({"idprof1": "123 456 789"}), "123456789")
        self.assertEqual(dolibarr._siren({"idprof2": "123 456 789 00012"}), "123456789")
        self.assertEqual(dolibarr._siren({"idprof1": "12"}), "")

    def test_note_html(self):
        self.assertEqual(dolibarr._note("<p>Un&nbsp;&amp; deux</p><p>trois<br/>quatre</p>"),
                         "Un & deux\ntrois\nquatre")


class RepriseTests(TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.source = dossier_de_reprise(self.tmp.name)

    def test_simulation_n_ecrit_rien_mais_rend_le_rapport(self):
        articles = Article.objects.count()  # tarifs horaires posés par une migration
        rapport = dolibarr.Reprise(self.source).lancer(appliquer=False)
        self.assertEqual(rapport.compte["clients"]["cree"], 3)
        self.assertEqual(rapport.compte["contrats"]["cree"], 1)
        self.assertEqual((Client.objects.count(), Contact.objects.count(), Contrat.objects.count(),
                          Article.objects.count()), (0, 0, 0, articles))

    def test_reprise_complete(self):
        rapport = dolibarr.Reprise(self.source).lancer(appliquer=True)
        self.assertEqual(dict(rapport.compte["clients"]), {"cree": 3, "ignore": 1})
        self.assertEqual(dict(rapport.compte["contacts"]), {"cree": 2, "ignore": 2})
        self.assertEqual(dict(rapport.compte["contrats"]), {"cree": 1, "ignore": 2, "erreur": 1})
        self.assertEqual(dict(rapport.compte["articles"]), {"cree": 2})

        duval = Client.objects.get(reference_externe="CU2103-0007")
        self.assertEqual(duval.code_client, "CU2103-0007")  # code Dolibarr gardé
        self.assertEqual((duval.categorie, duval.statut, duval.siren), ("tpe", "client", "123456789"))
        self.assertEqual(duval.notes, "Client fidèle depuis 2021")
        self.assertEqual(duval.note_privee, "Paie à 45 jours")
        site = duval.sites.get()
        self.assertEqual((site.nom, site.adresse, site.commune),
                         ("Siège", "12 rue des Artisans, Zone artisanale", "Valence"))

        durand = Client.objects.get(nom="DURAND Marie")
        self.assertEqual((durand.type, durand.statut, durand.email), ("part", "prospect", ""))
        ferme = Client.objects.get(nom="Cabinet Fermé")
        self.assertEqual(ferme.statut, "ancien")
        self.assertRegex(ferme.code_client, r"^CU\d{4}-\d{4}$")  # « C-0099 » : nouveau code
        self.assertGreater(int(ferme.code_client[-4:]), 12)  # le compteur suit les codes repris
        self.assertFalse(Client.objects.filter(nom="Grossiste Exemple").exists())

        sophie = Contact.objects.get(nom="Duval")
        self.assertEqual((sophie.email, sophie.role, sophie.mobile, sophie.parti),
                         ("sophie@duval.exemple.fr", "Gérante", "06 00 00 00 03", False))
        self.assertTrue(Contact.objects.get(nom="Martin").parti)
        self.assertEqual(list(sophie.clients.all()), [duval])

        contrat = duval.contrats.get()
        self.assertEqual(contrat.intitule, "CT2301-0001 · Infogérance")
        self.assertEqual((contrat.type, contrat.debut, contrat.fin), ("maintenance", date(2023, 1, 15), None))
        self.assertEqual(contrat.montant_ht, Decimal("240.00"))  # la ligne fermée ne compte pas
        services = {s.libelle: (s.quantite, s.notes) for s in ServiceCouvert.objects.filter(contrat=contrat)}
        self.assertEqual(services, {"Supervision poste": (8, "SUP-POSTE"), "Sauvegarde": (1, "SAUV · fermé")})

        assist = Article.objects.get(reference="ASSIST-DIST")
        self.assertEqual((assist.type, assist.unite, assist.prix_vente_ht, assist.actif),
                         ("service", "heure", Decimal("60.00"), True))
        mba = Article.objects.get(reference="MBA13")
        self.assertEqual((mba.prix_achat_ht, mba.ean, mba.actif), (Decimal("1149.00"), "0195949000000", False))

    def test_relancer_ne_cree_pas_de_doublon(self):
        dolibarr.Reprise(self.source).lancer(appliquer=True)
        avant = (Client.objects.count(), Contact.objects.count(), Contrat.objects.count(), Article.objects.count(),
                 ServiceCouvert.objects.count())
        rapport = dolibarr.Reprise(self.source).lancer(appliquer=True)
        self.assertEqual(avant, (Client.objects.count(), Contact.objects.count(), Contrat.objects.count(),
                                 Article.objects.count(), ServiceCouvert.objects.count()))
        self.assertEqual(rapport.compte["clients"]["cree"], 0)
        self.assertEqual(rapport.compte["contacts"]["inchange"], 2)
        self.assertEqual(rapport.compte["contrats"]["inchange"], 1)

    def test_fiche_existante_completee_sans_etre_ecrasee(self):
        existant = Client.objects.create(nom="Duval Menuiserie", siren="123456789", telephone="",
                                         notes="Saisi à la main")
        dolibarr.Reprise(self.source, elements=["clients"]).lancer(appliquer=True)
        existant.refresh_from_db()
        self.assertEqual(existant.nom, "Duval Menuiserie")  # reconnu par le SIREN, nom gardé
        self.assertEqual(existant.notes, "Saisi à la main")
        self.assertEqual(existant.telephone, "04 00 00 00 01")  # champ vide complété
        self.assertEqual(existant.reference_externe, "CU2103-0007")
        self.assertEqual(Client.objects.filter(siren="123456789").count(), 1)

    def test_une_fiche_en_erreur_ne_bloque_pas_les_autres(self):
        tiers = TIERS + [{"id": "5", "name": "", "client": "1"}]
        source = dossier_de_reprise(self.tmp.name, thirdparties=tiers)
        rapport = dolibarr.Reprise(source, elements=["clients"]).lancer(appliquer=True)
        self.assertEqual(rapport.compte["clients"]["erreur"], 1)
        self.assertEqual(Client.objects.count(), 3)

    def test_contrat_sans_date_en_erreur(self):
        rapport = dolibarr.Reprise(self.source).lancer(appliquer=True)
        erreurs = [ligne for ligne in rapport.lignes if ligne[:2] == ("contrats", "erreur")]
        self.assertEqual([e[2] for e in erreurs], ["CT2303-0004"])  # ni ligne ni date de contrat
        self.assertIn("date de début", erreurs[0][3])
        self.assertFalse(Contrat.objects.filter(intitule__startswith="CT2303-0004").exists())

    def test_contacts_seuls_se_rattachent_aux_clients_deja_repris(self):
        dolibarr.Reprise(self.source, elements=["clients"]).lancer(appliquer=True)
        rapport = dolibarr.Reprise(self.source, elements=["contacts"]).lancer(appliquer=True)
        self.assertEqual(rapport.compte["contacts"]["cree"], 2)
        self.assertEqual(rapport.compte["clients"]["cree"], 0)

    def test_nouveaux_codes(self):
        dolibarr.Reprise(self.source, garder_codes=False, elements=["clients"]).lancer(appliquer=True)
        self.assertFalse(Client.objects.filter(code_client="CU2103-0007").exists())
        self.assertTrue(Client.objects.filter(reference_externe="CU2103-0007").exists())


class SourceApiTests(TestCase):
    def reponse(self, donnees):
        r = mock.MagicMock()
        r.__enter__.return_value.read.return_value = json.dumps(donnees).encode()
        return r

    def test_pagination_et_cle_dans_l_en_tete(self):
        pages = [[{"id": str(i)} for i in range(dolibarr.PAR_PAGE)], [{"id": "x"}]]
        appels = []

        def ouvrir(requete, timeout):
            appels.append(requete)
            return self.reponse(pages[len(appels) - 1])

        with mock.patch("urllib.request.urlopen", ouvrir):
            fiches = dolibarr.SourceApi("https://erp.exemple.fr/", "cle-test").lire("thirdparties")
        self.assertEqual(len(fiches), dolibarr.PAR_PAGE + 1)
        self.assertTrue(appels[0].full_url.startswith("https://erp.exemple.fr/api/index.php/thirdparties?"))
        self.assertIn("page=1", appels[1].full_url)
        self.assertEqual(appels[0].get_header("Dolapikey"), "cle-test")

    def test_404_signifie_fin_de_liste(self):
        erreur = urllib.error.HTTPError("u", 404, "Not found", {}, io.BytesIO(b""))
        with mock.patch("urllib.request.urlopen", side_effect=erreur):
            self.assertEqual(dolibarr.SourceApi("https://erp.exemple.fr", "k").lire("contacts"), [])

    def test_cle_refusee(self):
        erreur = urllib.error.HTTPError("u", 401, "Unauthorized", {}, io.BytesIO(b""))
        with mock.patch("urllib.request.urlopen", side_effect=erreur):
            with self.assertRaisesMessage(dolibarr.SourceIllisible, "refuse la clé"):
                dolibarr.SourceApi("https://erp.exemple.fr", "k").lire("contacts")

    def test_cle_absente(self):
        with self.assertRaises(dolibarr.SourceIllisible):
            dolibarr.SourceApi("https://erp.exemple.fr", "")


class CommandeTests(TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        dossier_de_reprise(self.tmp.name)

    def test_simulation_par_defaut(self):
        sortie = io.StringIO()
        call_command("importer_dolibarr", dossier=self.tmp.name, stdout=sortie)
        self.assertIn("SIMULATION", sortie.getvalue())
        self.assertEqual(Client.objects.count(), 0)

    def test_appliquer_et_rapport_csv(self):
        rapport = Path(self.tmp.name) / "rapport.csv"
        call_command("importer_dolibarr", dossier=self.tmp.name, appliquer=True, rapport=str(rapport),
                     type_contrat="forfait", stdout=io.StringIO())
        self.assertEqual(Client.objects.count(), 3)
        self.assertEqual(set(Contrat.objects.values_list("type", flat=True)), {"forfait"})
        self.assertIn("Menuiserie Duval", rapport.read_text(encoding="utf-8-sig"))

    def test_elements_inconnus(self):
        with self.assertRaises(CommandError):
            call_command("importer_dolibarr", dossier=self.tmp.name, elements="factures", stdout=io.StringIO())

    def test_sauvegarder(self):
        cible = Path(self.tmp.name) / "copie"
        source = mock.MagicMock()
        source.lire.side_effect = lambda r: [{"id": "1", "ressource": r}]
        with mock.patch.object(dolibarr, "SourceApi", return_value=source):
            call_command("importer_dolibarr", api="https://erp.exemple.fr", sauvegarder=str(cible),
                         stdout=io.StringIO())
        self.assertEqual(json.loads((cible / "contracts.json").read_text())[0]["ressource"], "contracts")
        self.assertEqual(Client.objects.count(), 0)
