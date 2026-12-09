from decimal import Decimal

from django.contrib.auth.models import User
from django.core.exceptions import ValidationError
from django.test import TestCase, override_settings

from achats.models import (ArticleFournisseur, BonLivraison, CommandeFournisseur, Entrepot, Fournisseur,
                           LigneLivraison, MouvementStock, NumeroSerie, ReglageStock, ajuster, cout_moyen,
                           quantite_en_stock, receptionner, transferer)
from catalogue.models import Article
from clients.models import Client, Site
from commandes.models import BonCommande, LigneBonCommande
from droits.models import GroupeAuthentik, Module
from droits.modules import creer_modules_manquants, modules_de

AVEC = override_settings(PSA_OPTIONS=frozenset({"achats_stock"}))
SANS = override_settings(PSA_OPTIONS=frozenset())


def bon_commande(client, article, quantite):
    bc = BonCommande.objects.create(client=client, objet="Matériel")
    ligne = LigneBonCommande.objects.create(
        bon_commande=bc, article=article, libelle=article.libelle, quantite=quantite,
        prix_unitaire=Decimal("900"), type=LigneBonCommande.Type.PRODUIT,
        approvisionnement=LigneBonCommande.Appro.A_COMMANDER, fournisseur="Grossiste Exemple")
    return bc, ligne


class Donnees(TestCase):
    def setUp(self):
        self.portable = Article.objects.create(libelle="Portable 14 pouces", type="produit",
                                               prix_achat_ht=Decimal("700"))
        self.cable = Article.objects.create(libelle="Câble RJ45 2 m", type="produit", prix_achat_ht=Decimal("2"))
        self.fournisseur = Fournisseur.objects.create(nom="Grossiste Exemple", siren="123456789")
        ArticleFournisseur.objects.create(article=self.portable, fournisseur=self.fournisseur,
                                          reference="NB-14", prix_achat=Decimal("650"))
        self.alpha = Client.objects.create(nom="Cabinet Alpha", statut="client")
        self.beta = Client.objects.create(nom="Boulangerie Beta", statut="client")
        Site.objects.create(client=self.alpha, nom="Siège", adresse="1 rue de l'Exemple", code_postal="26000",
                            commune="Valence")
        self.bc1, self.l1 = bon_commande(self.alpha, self.portable, 3)
        self.bc2, self.l2 = bon_commande(self.beta, self.portable, 2)
        self.entrepot = Entrepot.par_defaut()

    def commande_passee(self):
        cf = CommandeFournisseur.depuis_besoins(self.fournisseur, [self.l1, self.l2])
        cf.envoyer("GX-4521")
        return cf


class CommandeFournisseurTests(Donnees):
    def test_une_commande_sert_plusieurs_bons_de_commande(self):
        cf = CommandeFournisseur.depuis_besoins(self.fournisseur, [self.l1, self.l2])
        self.assertTrue(cf.numero.startswith("CF"))
        ligne = cf.lignes.get()
        self.assertEqual(ligne.quantite, 5)
        self.assertEqual(ligne.prix_unitaire, Decimal("650"))  # prix du fournisseur, pas celui du catalogue
        self.assertEqual(ligne.reference, "NB-14")
        self.assertEqual(set(ligne.lignes_client.all()), {self.l1, self.l2})
        self.assertEqual(set(cf.bons_commande()), {self.bc1, self.bc2})

    def test_passer_la_commande_met_a_jour_les_bons_de_commande(self):
        self.commande_passee()
        for l in (self.l1, self.l2):
            l.refresh_from_db()
            self.assertEqual(l.approvisionnement, LigneBonCommande.Appro.COMMANDE)
            self.assertEqual(l.commande_fournisseur, "GX-4521")
            self.assertIsNotNone(l.commande_le)
        self.bc1.refresh_from_db()
        self.assertEqual(self.bc1.statut, BonCommande.Statut.EN_COURS)

    def test_annuler_remet_les_lignes_a_commander(self):
        cf = self.commande_passee()
        cf.annuler()
        self.l1.refresh_from_db()
        self.assertEqual(self.l1.approvisionnement, LigneBonCommande.Appro.A_COMMANDER)
        self.assertEqual(self.l1.commande_fournisseur, "")

    def test_reception_partielle_puis_complete(self):
        cf = self.commande_passee()
        ligne = cf.lignes.get()
        receptionner(cf, {ligne.pk: 2}, entrepot=self.entrepot)
        cf.refresh_from_db()
        self.assertEqual(cf.statut, CommandeFournisseur.Statut.PARTIELLE)
        self.assertEqual(quantite_en_stock(self.portable), 2)
        self.l1.refresh_from_db()
        self.assertEqual(self.l1.approvisionnement, LigneBonCommande.Appro.COMMANDE)
        with self.assertRaises(ValidationError):
            receptionner(cf, {ligne.pk: 4}, entrepot=self.entrepot)  # 3 restent attendus
        receptionner(cf, {ligne.pk: 3}, entrepot=self.entrepot)
        cf.refresh_from_db()
        self.assertEqual(cf.statut, CommandeFournisseur.Statut.RECUE)
        self.assertEqual(quantite_en_stock(self.portable), 5)
        self.l1.refresh_from_db()
        self.assertEqual(self.l1.approvisionnement, LigneBonCommande.Appro.RECU)

    def test_achat_en_dollars_valorise_le_stock_en_euros(self):
        cf = CommandeFournisseur.objects.create(fournisseur=self.fournisseur, devise="USD",
                                                taux_change=Decimal("0.9"))
        ligne = cf.lignes.create(article=self.cable, libelle="Câble", quantite=10, prix_unitaire=Decimal("3"))
        cf.envoyer()
        receptionner(cf, {ligne.pk: 10}, entrepot=self.entrepot)
        self.assertEqual(MouvementStock.objects.get().cout_unitaire, Decimal("2.7"))
        self.assertEqual(cf.total_principal, Decimal("27.00"))
        self.assertEqual(cout_moyen(self.cable), Decimal("2.7"))

    def test_series_obligatoires_et_uniques(self):
        ReglageStock.objects.create(article=self.portable, suivi_serie=True)
        cf = self.commande_passee()
        ligne = cf.lignes.get()
        with self.assertRaises(ValidationError):
            receptionner(cf, {ligne.pk: 2}, series={ligne.pk: ["SN1"]}, entrepot=self.entrepot)
        receptionner(cf, {ligne.pk: 2}, series={ligne.pk: ["SN1", "SN2"]}, entrepot=self.entrepot)
        self.assertEqual(NumeroSerie.objects.filter(statut="en_stock").count(), 2)
        with self.assertRaises(ValidationError):
            receptionner(cf, {ligne.pk: 1}, series={ligne.pk: ["SN1"]}, entrepot=self.entrepot)

    def test_ligne_deja_commandee_ne_revient_pas_dans_les_besoins(self):
        from achats.views import besoins_qs
        self.assertEqual(set(besoins_qs()), {self.l1, self.l2})
        CommandeFournisseur.depuis_besoins(self.fournisseur, [self.l1])
        self.assertEqual(list(besoins_qs()), [self.l2])


class StockTests(Donnees):
    def test_livraison_sort_du_stock_et_attribue_les_series(self):
        ReglageStock.objects.create(article=self.portable, suivi_serie=True)
        cf = self.commande_passee()
        ligne = cf.lignes.get()
        receptionner(cf, {ligne.pk: 3}, series={ligne.pk: ["A1", "A2", "A3"]}, entrepot=self.entrepot)
        bl = BonLivraison.depuis_bon_commande(self.bc1)
        self.assertEqual(bl.site.nom, "Siège")
        l = bl.lignes.get()
        self.assertEqual(l.quantite, 3)
        with self.assertRaises(ValidationError):
            bl.valider()  # séries manquantes
        l.numeros_serie = "A1\nA2\nA9"
        l.save()
        with self.assertRaises(ValidationError):
            bl.valider()  # A9 inconnu
        l.numeros_serie = "A1\nA2\nA3"
        l.save()
        bl.valider()
        self.assertEqual(quantite_en_stock(self.portable), 0)
        self.assertEqual(set(NumeroSerie.objects.filter(client=self.alpha).values_list("numero", flat=True)),
                         {"A1", "A2", "A3"})
        self.assertEqual(MouvementStock.objects.get(type="livraison").cout_unitaire, Decimal("650"))

    def test_livraison_refusee_sans_stock(self):
        bl = BonLivraison.objects.create(client=self.beta, entrepot=self.entrepot)
        LigneLivraison.objects.create(bon_livraison=bl, article=self.cable, libelle="Câble", quantite=5)
        with self.assertRaises(ValidationError):
            bl.valider()
        ajuster(self.cable, self.entrepot, 5, cout_unitaire=Decimal("2"))
        bl.valider()
        self.assertEqual(quantite_en_stock(self.cable), 0)

    def test_inventaire_et_transfert(self):
        camion = Entrepot.objects.create(nom="Véhicule d'intervention")
        ajuster(self.cable, self.entrepot, 20)
        self.assertIsNone(ajuster(self.cable, self.entrepot, 20))
        transferer(self.cable, self.entrepot, camion, 8)
        self.assertEqual(quantite_en_stock(self.cable, self.entrepot), 12)
        self.assertEqual(quantite_en_stock(self.cable, camion), 8)
        with self.assertRaises(ValidationError):
            transferer(self.cable, camion, self.entrepot, 9)
        ajuster(self.cable, camion, 6, motif="Comptage")
        self.assertEqual(quantite_en_stock(self.cable), 18)

    def test_un_seul_entrepot_par_defaut(self):
        autre = Entrepot.objects.create(nom="Dépôt", defaut=True)
        self.entrepot.refresh_from_db()
        self.assertFalse(self.entrepot.defaut)
        self.assertEqual(Entrepot.par_defaut(), autre)


class OptionTests(Donnees):
    def setUp(self):
        super().setUp()
        self.admin = User.objects.create_superuser("admin", "admin@exemple.fr", "x")
        self.client.force_login(self.admin)

    @SANS
    def test_option_desactivee_masque_le_module(self):
        self.assertEqual(self.client.get("/achats/").status_code, 404)
        self.assertEqual(self.client.get("/achats/stock/").status_code, 404)
        self.assertNotIn("achats", modules_de(self.admin))
        page = self.client.get(f"/commandes/{self.bc1.pk}/")
        self.assertNotContains(page, "/achats/")

    @AVEC
    def test_option_activee_ouvre_le_module(self):
        self.assertIn("achats", modules_de(self.admin))
        page = self.client.get(f"/commandes/{self.bc1.pk}/")
        self.assertContains(page, "Préparer la commande fournisseur")
        self.assertContains(page, "/achats/stock/")  # menu

    @AVEC
    def test_groupe_office_ouvre_le_module(self):
        creer_modules_manquants()
        office = GroupeAuthentik.objects.get(nom="Office")
        self.assertTrue(Module.objects.get(code="achats").groupes.filter(pk=office.pk).exists())
        compta = User.objects.create_user("compta", is_staff=True)
        compta.groupes_authentik.add(office)
        self.assertIn("achats", modules_de(compta))
        with override_settings(PSA_OPTIONS=frozenset()):
            self.assertNotIn("achats", modules_de(compta))

    @AVEC
    def test_parcours_complet_par_les_ecrans(self):
        page = self.client.get("/achats/besoins/")
        self.assertContains(page, self.bc1.numero)
        r = self.client.post("/achats/besoins/", {"lignes": [self.l1.pk, self.l2.pk],
                                                  "fournisseur": self.fournisseur.pk})
        cf = CommandeFournisseur.objects.get()
        self.assertRedirects(r, f"/achats/{cf.pk}/")
        self.client.post(f"/achats/{cf.pk}/action/", {"action": "envoyer", "reference": "GX-1"})
        cf.refresh_from_db()
        self.assertEqual(cf.statut, "envoyee")
        ligne = cf.lignes.get()
        self.assertEqual(self.client.get(f"/achats/{cf.pk}/recevoir/").status_code, 200)
        r = self.client.post(f"/achats/{cf.pk}/recevoir/", {
            "entrepot": self.entrepot.pk, f"q_{ligne.pk}": "5", f"s_{ligne.pk}": "", "bl": "BL-77"})
        self.assertRedirects(r, f"/achats/{cf.pk}/")
        self.assertEqual(quantite_en_stock(self.portable), 5)
        r = self.client.post(f"/achats/livraisons/depuis-bc/{self.bc2.pk}/")
        bl = BonLivraison.objects.get()
        self.assertRedirects(r, f"/achats/livraisons/{bl.pk}/modifier/")
        self.client.post(f"/achats/livraisons/{bl.pk}/action/", {"action": "valider"})
        bl.refresh_from_db()
        self.assertEqual(bl.statut, "livre")
        self.assertEqual(quantite_en_stock(self.portable), 3)
        for url in ("/achats/", "/achats/?filtre=toutes", f"/achats/{cf.pk}/", "/achats/fournisseurs/",
                    f"/achats/fournisseurs/{self.fournisseur.pk}/", f"/achats/fournisseurs/{self.fournisseur.pk}/modifier/",
                    "/achats/fournisseurs/nouveau/", "/achats/nouvelle/", "/achats/stock/", "/achats/stock/?q=portable",
                    f"/achats/stock/article/{self.portable.pk}/", "/achats/stock/mouvements/", "/achats/stock/series/",
                    "/achats/entrepots/", "/achats/entrepots/nouveau/", "/achats/livraisons/?filtre=tous",
                    f"/achats/livraisons/{bl.pk}/", "/achats/livraisons/nouveau/"):
            with self.subTest(url=url):
                self.assertEqual(self.client.get(url).status_code, 200)

    @AVEC
    def test_saisie_d_une_commande_et_d_un_fournisseur(self):
        r = self.client.post("/achats/fournisseurs/nouveau/", {
            "nom": "Éditeur US", "siren": "", "devise": "USD", "actif": "on",
            "tarifs-TOTAL_FORMS": "1", "tarifs-INITIAL_FORMS": "0",
            "tarifs-0-article": self.cable.pk, "tarifs-0-prix_achat": "1.50", "tarifs-0-devise": "USD"})
        f = Fournisseur.objects.get(nom="Éditeur US")
        self.assertRedirects(r, f"/achats/fournisseurs/{f.pk}/")
        self.assertEqual(f.tarifs.get().prix_achat, Decimal("1.50"))
        r = self.client.post("/achats/nouvelle/", {
            "fournisseur": f.pk, "devise": "USD", "taux_change": "0.92", "frais_port": "0",
            "entrepot": self.entrepot.pk,
            "lignes-TOTAL_FORMS": "2", "lignes-INITIAL_FORMS": "0",
            "lignes-0-article": self.cable.pk, "lignes-0-quantite": "100", "lignes-0-prix_unitaire": "1.50",
            "lignes-1-quantite": "1", "lignes-1-prix_unitaire": "0"})
        cf = CommandeFournisseur.objects.get(fournisseur=f)
        self.assertRedirects(r, f"/achats/{cf.pk}/")
        self.assertEqual(cf.lignes.get().libelle, self.cable.libelle)
        self.assertEqual(cf.total_principal, Decimal("138.00"))

    @AVEC
    def test_siren_invalide_refuse(self):
        r = self.client.post("/achats/fournisseurs/nouveau/", {
            "nom": "Mauvais", "siren": "12AB", "devise": "EUR",
            "tarifs-TOTAL_FORMS": "0", "tarifs-INITIAL_FORMS": "0"})
        self.assertEqual(r.status_code, 200)
        self.assertFalse(Fournisseur.objects.filter(nom="Mauvais").exists())


class DevisePrincipaleTests(Donnees):
    """Les achats se ramènent à la devise principale de l'installation, pas à l'euro en dur."""

    def setUp(self):
        super().setUp()
        from installation.models import Installation
        from langues import devises
        devises.vider_cache()
        self.addCleanup(devises.vider_cache)
        i = Installation.obtenir()
        i.devise = "USD"
        i.save()

    def test_devise_par_defaut_des_fournisseurs_et_commandes(self):
        f = Fournisseur.objects.create(nom="Grossiste US")
        self.assertEqual(f.devise, "USD")
        self.assertEqual(CommandeFournisseur.objects.create(fournisseur=f).devise, "USD")

    def test_achat_en_euros_valorise_le_stock_en_dollars(self):
        cf = CommandeFournisseur.objects.create(fournisseur=self.fournisseur, devise="EUR",
                                                taux_change=Decimal("1.1"))
        ligne = cf.lignes.create(article=self.cable, libelle="Câble", quantite=10, prix_unitaire=Decimal("2"))
        self.assertFalse(cf.en_devise_principale)
        cf.envoyer()
        receptionner(cf, {ligne.pk: 10}, entrepot=self.entrepot)
        self.assertEqual(cf.total_principal, Decimal("22.00"))
        self.assertEqual(cout_moyen(self.cable), Decimal("2.2"))

    def test_taux_force_a_1_dans_la_devise_principale_seulement(self):
        from achats.forms import CommandeFournisseurForm
        donnees = {"fournisseur": self.fournisseur.pk, "frais_port": "0", "entrepot": self.entrepot.pk}
        form = CommandeFournisseurForm({**donnees, "devise": "USD", "taux_change": "0.5"})
        self.assertTrue(form.is_valid(), form.errors)
        self.assertEqual(form.cleaned_data["taux_change"], 1)
        form = CommandeFournisseurForm({**donnees, "devise": "EUR", "taux_change": "1.1"})
        self.assertTrue(form.is_valid(), form.errors)
        self.assertEqual(form.cleaned_data["taux_change"], Decimal("1.1"))

    @AVEC
    def test_ecrans_en_dollars(self):
        admin = User.objects.create_superuser("admin", "admin@exemple.fr", "x")
        self.client.force_login(admin)
        cf = CommandeFournisseur.objects.create(fournisseur=self.fournisseur, devise="EUR",
                                                taux_change=Decimal("1.1"))
        cf.lignes.create(article=self.cable, libelle="Câble", quantite=10, prix_unitaire=Decimal("2"))
        page = self.client.get(f"/achats/{cf.pk}/").content.decode()
        self.assertIn("20,00 €", page)   # total dans la devise de la commande
        self.assertIn("22,00 $", page)   # ramené à la devise principale
        liste = self.client.get("/achats/").content.decode()
        self.assertIn("22,00 $", liste)
