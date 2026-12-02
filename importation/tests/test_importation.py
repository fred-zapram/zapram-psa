from decimal import Decimal

from django.contrib.auth.models import User
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase

from catalogue.models import Article
from clients.models import Client, Contact
from importation import moteur
from importation.champs import TYPES, cibles, normaliser
from importation.models import Correspondance, Importation


def fichier(texte, nom="clients.csv", encodage="utf-8"):
    return SimpleUploadedFile(nom, texte.encode(encodage), content_type="text/csv")


class LectureTests(TestCase):
    def test_point_virgule_et_bom(self):
        entetes, lignes, sep, enc = moteur.lire_csv("﻿Nom;Ville\nDuval;Valence\n\n;\nMartin;Vannes\n".encode())
        self.assertEqual((entetes, sep, enc), (["Nom", "Ville"], ";", "utf-8"))
        self.assertEqual(lignes, [[2, ["Duval", "Valence"]], [5, ["Martin", "Vannes"]]])

    def test_virgule_guillemets_et_windows_1252(self):
        contenu = 'Société,Prix\n"Café, épicerie","1 234,50"\n'.encode("cp1252")
        entetes, lignes, sep, enc = moteur.lire_csv(contenu)
        self.assertEqual((entetes, sep, enc), (["Société", "Prix"], ",", "cp1252"))
        self.assertEqual(lignes[0][1], ["Café, épicerie", "1 234,50"])

    def test_ligne_sep_d_excel_et_colonnes_manquantes(self):
        entetes, lignes, sep, _ = moteur.lire_csv(b"sep=,\nA,B,C\n1\n")
        self.assertEqual((sep, entetes, lignes), (",", ["A", "B", "C"], [[3, ["1", "", ""]]]))

    def test_fichiers_refuses(self):
        for contenu in (b"", b"Nom;Ville\n", b"\n\n"):
            with self.assertRaises(moteur.FichierIllisible):
                moteur.lire_csv(contenu)
        with self.assertRaises(moteur.FichierIllisible):
            moteur.lire_csv(b"Nom\n" + b"x\n" * (moteur.LIGNES_MAX + 1))

    def test_nombres_a_la_francaise(self):
        for texte, attendu in [("1 234,50 €", "1234.50"), ("1.234,5", "1234.50"), ("1,234.5", "1234.50"),
                               ("12", "12.00"), ("0,333", "0.33")]:
            self.assertEqual(moteur._decimal(texte), Decimal(attendu))
        for texte in ("abc", "-5"):
            with self.assertRaises(ValueError):
                moteur._decimal(texte)


class ChampsTests(TestCase):
    def test_pas_de_synonyme_en_double(self):
        for type_ in TYPES:
            vus = {}
            for c in cibles(type_):
                for n in c.noms():
                    self.assertNotIn(n, vus, f"{type_} : « {n} » pour {c.code} et {vus.get(n)}")
                    vus[n] = c.code

    def test_le_modele_se_mappe_tout_seul(self):
        for type_ in TYPES:
            entetes, _, _, _ = moteur.lire_csv(moteur.modele_csv(type_).encode("utf-8"))
            propositions = moteur.proposer(type_, entetes)
            self.assertEqual([p[0] for p in propositions.values()], [c.code for c in cibles(type_)])

    def test_proposition_d_apres_les_entetes(self):
        p = moteur.proposer("clients", ["Raison sociale", "N° SIRET", "Ville", "Courriel", "Colonne bizarre",
                                        "Société"])
        self.assertEqual([v[0] for v in p.values()], ["nom", "siren", "commune", "email", "", ""])


class ParcoursTests(TestCase):
    def setUp(self):
        self.camille = User.objects.create_superuser("camille", password="x")
        self.client.force_login(self.camille)

    def envoyer(self, texte, type_="clients"):
        r = self.client.post("/reglages/importation/", {"type": type_, "fichier": fichier(texte)})
        imp = Importation.objects.latest("pk")
        self.assertRedirects(r, f"/reglages/importation/{imp.pk}/")
        return imp

    def mapper(self, imp, colonnes, **options):
        donnees = {f"col_{i}": c for i, c in enumerate(colonnes)}
        donnees.update({"doublons": "ignorer", "memoriser": "1"}, **options)
        return self.client.post(f"/reglages/importation/{imp.pk}/", donnees)

    def test_reserve_aux_administrateurs(self):
        self.client.force_login(User.objects.create_user("jp", password="x", is_staff=True))
        self.assertNotEqual(self.client.get("/reglages/importation/").status_code, 200)

    def test_pages_et_modeles(self):
        for url in ["/reglages/importation/", "/reglages/importation/?type=articles", "/produits/"]:
            self.assertEqual(self.client.get(url).status_code, 200, url)
        r = self.client.get("/reglages/importation/modele/clients.csv")
        self.assertEqual(r["Content-Type"], "text/csv; charset=utf-8")
        self.assertTrue(r.content.decode("utf-8").startswith("﻿Raison sociale ou nom;"))
        self.assertEqual(self.client.get("/reglages/importation/modele/autre.csv").status_code, 404)
        self.assertContains(self.client.get("/"), "/reglages/importation/")

    def test_import_de_clients_de_bout_en_bout(self):
        Client.objects.create(nom="Menuiserie Duval", siren="123456789")
        texte = ("Raison sociale;Type;SIRET;Ville;CP;Contact;Prénom contact;Mobile;Email;Ancien n°\n"
                 "Boulangerie Martin;TPE;98765432100012;Vannes;56000;Martin;Paul;06 11 22 33 44;"
                 "contact@martin.fr;C001\n"
                 "DURAND;Particulier;;Valence;26000;;;;marie@exemple;C002\n"
                 "Duval SARL;PME;123 456 789;;;;;;;C003\n"
                 "Mairie de Colmar;Collectivité;;Colmar;;;;;;C004\n"
                 ";TPE;;;;;;;;C005\n"
                 "Asso du Lac;Club sportif;;;;;;;;C006\n"
                 "Boulangerie Martin;TPE;;;;;;;;C007\n")
        imp = self.envoyer(texte)
        self.assertEqual(imp.correspondances, {"0": "nom", "1": "categorie", "2": "siren", "3": "commune",
                                               "4": "code_postal", "5": "contact_nom", "6": "contact_prenom",
                                               "7": "contact_mobile", "8": "email", "9": "reference_externe"})
        self.assertContains(self.client.get(f"/reglages/importation/{imp.pk}/"), "Boulangerie Martin")
        r = self.mapper(imp, ["nom", "categorie", "siren", "commune", "code_postal", "contact_nom",
                              "contact_prenom", "contact_mobile", "email", "reference_externe"],
                        valeur_defaut="prospect")
        self.assertRedirects(r, f"/reglages/importation/{imp.pk}/apercu/")
        self.assertEqual(Correspondance.objects.get(type="clients", entete="ancien n").champ, "reference_externe")

        r = self.client.get(f"/reglages/importation/{imp.pk}/apercu/")
        self.assertEqual(r.context["total"], {"creer": 3, "completer": 0, "maj": 0, "ignorer": 2, "erreur": 2,
                                              "avertissements": 1})
        self.assertContains(r, "même SIREN que")
        self.assertContains(r, "même nom que la ligne 2 du fichier")
        self.assertContains(r, "Type de client « Club sportif » non reconnu")
        self.assertContains(r, "Raison sociale ou nom vide")
        self.assertContains(r, "Importer 3 clients")
        self.assertEqual(Client.objects.count(), 1)  # l'aperçu n'écrit rien

        r = self.client.post(f"/reglages/importation/{imp.pk}/importer/")
        self.assertRedirects(r, f"/reglages/importation/{imp.pk}/resultat/")
        martin = Client.objects.get(nom="Boulangerie Martin")
        self.assertEqual((martin.categorie, martin.statut, martin.siren, martin.reference_externe, martin.responsable),
                         ("tpe", "prospect", "987654321", "C001", self.camille))
        self.assertRegex(martin.code_client, r"^CU\d{4}-0002$")
        self.assertEqual(martin.sites.get().commune, "Vannes")
        self.assertEqual(str(martin.contacts.get()), "Paul Martin")
        durand = Client.objects.get(nom="DURAND")
        self.assertEqual((durand.type, durand.email), ("part", ""))
        self.assertEqual(Client.objects.get(nom="Mairie de Colmar").categorie, "collectivite")
        imp.refresh_from_db()
        self.assertEqual(imp.rapport["compte"], {"crees": 3, "mis_a_jour": 0, "ignores": 2, "erreurs": 2})
        r = self.client.get(f"/reglages/importation/{imp.pk}/resultat/")
        self.assertContains(r, martin.code_client)
        rejets = self.client.get(f"/reglages/importation/{imp.pk}/rejets.csv").content.decode("utf-8")
        self.assertEqual(rejets.count("\r\n"), 5)
        self.assertIn("Motif du rejet", rejets)
        self.assertIn("Doublon : même SIREN que", rejets)
        # Une fois importé, on ne peut ni réimporter ni revenir au mappage.
        self.client.post(f"/reglages/importation/{imp.pk}/importer/")
        self.assertEqual(Client.objects.count(), 4)
        self.assertRedirects(self.client.get(f"/reglages/importation/{imp.pk}/"),
                             f"/reglages/importation/{imp.pk}/resultat/")

    def test_particulier_prenom_et_siren(self):
        imp = self.envoyer("Nom;Prénom;Type;SIREN\ndurand;Marie;particulier;\nPetit;Luc;Particulier;123456789\n")
        self.mapper(imp, ["nom", "prenom", "categorie", "siren"])
        lignes = moteur.analyser(Importation.objects.get(pk=imp.pk))
        self.assertEqual(lignes[0].valeurs["nom"], "DURAND Marie")
        self.assertEqual(lignes[1].erreurs, ["Un particulier n'a pas de SIREN"])

    def test_mappage_incomplet_ou_en_double(self):
        imp = self.envoyer("Ville;Pays\nValence;France\n")
        r = self.mapper(imp, ["commune", "commune"])
        self.assertContains(r, "est choisi pour deux colonnes")
        self.assertContains(r, "Raison sociale ou nom")
        self.assertEqual(Importation.objects.get(pk=imp.pk).etat, "mappage")
        self.assertRedirects(self.client.get(f"/reglages/importation/{imp.pk}/apercu/"),
                             f"/reglages/importation/{imp.pk}/")

    def test_completer_un_client_existant(self):
        c = Client.objects.create(nom="Menuiserie Duval", telephone="04 65 71 00 00", notes="Client fidèle.")
        imp = self.envoyer("Nom;Téléphone;E-mail;Notes;Ville\n"
                           "MENUISERIE DUVAL;01 02 03 04 05;contact@duval.fr;Repris de l'ancien fichier;Valence\n")
        self.mapper(imp, ["nom", "telephone", "email", "notes", "commune"], doublons="completer")
        self.client.post(f"/reglages/importation/{imp.pk}/importer/")
        c.refresh_from_db()
        self.assertEqual((c.telephone, c.email), ("04 65 71 00 00", "contact@duval.fr"))
        self.assertEqual(c.notes, "Client fidèle.\n\nRepris de l'ancien fichier")
        self.assertEqual(c.sites.get().commune, "Valence")
        self.assertEqual(Client.objects.count(), 1)

    def test_mettre_a_jour_et_contact_existant(self):
        c = Client.objects.create(nom="Duval", email="contact@duval.fr", telephone="04")
        contact = Contact.objects.create(nom="Duval", prenom="Sophie")
        contact.clients.add(c)
        imp = self.envoyer("Société;Mail;Tel;Contact;Prénom contact;Fonction\n"
                           "Menuiserie Duval;contact@duval.fr;05;Duval;Sophie;Gérante\n")
        self.mapper(imp, ["nom", "email", "telephone", "contact_nom", "contact_prenom", "contact_role"],
                    doublons="maj")
        self.client.post(f"/reglages/importation/{imp.pk}/importer/")
        c.refresh_from_db()
        contact.refresh_from_db()
        self.assertEqual((c.nom, c.telephone, contact.role), ("Menuiserie Duval", "05", "Gérante"))
        self.assertEqual(Contact.objects.count(), 1)

    def test_correspondances_memorisees(self):
        imp = self.envoyer("Dénomination bizarre;Ville\nDuval;Valence\n")
        self.assertEqual(imp.correspondances["0"], "")
        self.mapper(imp, ["nom", ""])
        imp2 = self.envoyer("Ville;Dénomination bizarre\nValence;Duval\n")
        self.assertEqual(imp2.correspondances, {"0": "", "1": "nom"})
        self.assertContains(self.client.get(f"/reglages/importation/{imp2.pk}/"), "mémorisé")

    def test_abandonner(self):
        imp = self.envoyer("Nom\nDuval\n")
        r = self.client.post(f"/reglages/importation/{imp.pk}/abandonner/")
        self.assertRedirects(r, "/reglages/importation/?type=clients")
        self.assertFalse(Importation.objects.exists())

    def test_fichier_illisible(self):
        r = self.client.post("/reglages/importation/", {"type": "clients", "fichier": fichier("Nom\n")},
                             follow=True)
        self.assertContains(r, "ne contient que la ligne d&#x27;en-têtes")
        self.assertFalse(Importation.objects.exists())

    def test_import_d_articles(self):
        Article.objects.create(libelle="Ancien", reference="MBA13")
        texte = ("Désignation;Nature;Réf;Marque;Part number;EAN;Prix achat;Prix HT;Prix TTC;TVA;Unité;Récurrent\n"
                 "MacBook Air 13;Matériel;;Apple;MW123FN/A;0195949000000;1 149,00;1 399,00;;20 %;pièce;non\n"
                 "Assistance à distance;Prestation;ASSIST;;;;;;72,00;20;heure;\n"
                 "Licence Microsoft 365;Licence;M365;Microsoft;;;9,40;;;0,2;utilisateur / mois;oui\n"
                 "MacBook ancien;Produit;mba13;;;;;;;;;\n"
                 "Carte cadeau;Bon;;;;;;abc;;;;\n")
        imp = self.envoyer(texte, "articles")
        self.assertEqual(list(imp.correspondances.values()),
                         ["libelle", "type", "reference", "marque", "reference_fabricant", "ean", "prix_achat_ht",
                          "prix_vente_ht", "prix_vente_ttc", "taux_tva", "unite", "recurrent"])
        self.mapper(imp, list(imp.correspondances.values()), doublons="ignorer", valeur_defaut="service")
        total = self.client.get(f"/reglages/importation/{imp.pk}/apercu/").context["total"]
        self.assertEqual((total["creer"], total["ignorer"], total["erreur"]), (3, 1, 1))
        self.client.post(f"/reglages/importation/{imp.pk}/importer/")
        mac = Article.objects.get(libelle="MacBook Air 13")
        self.assertEqual((mac.type, mac.prix_achat_ht, mac.prix_vente_ht, mac.taux_tva, mac.marge, mac.unite),
                         ("produit", Decimal("1149.00"), Decimal("1399.00"), Decimal("20.00"), Decimal("250.00"),
                          "piece"))
        self.assertEqual(mac.reference, "ART-00001")
        assistance = Article.objects.get(reference="ASSIST")
        self.assertEqual((assistance.type, assistance.prix_vente_ht, assistance.unite),
                         ("service", Decimal("60.00"), "heure"))
        m365 = Article.objects.get(reference="M365")
        self.assertEqual((m365.type, m365.recurrent, m365.unite, m365.taux_tva),
                         ("produit", True, "utilisateur_mois", Decimal("20.00")))
        self.assertContains(self.client.get("/produits/?q=macbook"), "MacBook Air 13")
        self.assertContains(self.client.get("/produits/?type=service"), "Assistance à distance")


class CatalogueTests(TestCase):
    def test_reference_automatique(self):
        Article.objects.create(libelle="A", reference="ART-00007")
        Article.objects.create(libelle="B", reference="PERSO")
        self.assertEqual(Article.objects.create(libelle="C").reference, "ART-00008")

    def test_catalogue_vide(self):
        Article.objects.all().delete()  # la migration facturation 0002 crée les deux tarifs horaires
        self.client.force_login(User.objects.create_superuser("camille", password="x"))
        self.assertContains(self.client.get("/produits/"), "Le catalogue est vide")
