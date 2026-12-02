from decimal import Decimal

from django.test import TestCase

from django.test import override_settings

from clients.models import Client, Site, TrancheDeplacement, creer_grille_exemple, prix_deplacement


class GrilleVideTests(TestCase):
    def test_installation_neuve_sans_grille_tout_est_sur_devis(self):
        self.assertEqual(TrancheDeplacement.objects.count(), 0)
        self.assertIsNone(prix_deplacement(3))


class GrilleDeplacementTests(TestCase):
    """Grille d'exemple, distances aller-retour."""

    def setUp(self):
        creer_grille_exemple()

    def test_grille_d_exemple_jamais_en_double(self):
        creer_grille_exemple()
        self.assertEqual(TrancheDeplacement.objects.count(), 5)

    @override_settings(DEPLACEMENT_MAJORATION_MONTAGNE=10)
    def test_majoration_montagne_reglable(self):
        self.assertEqual(prix_deplacement(25, montagne=True), Decimal("33.00"))

    def test_tranches(self):
        cas = [(0, "0.00"), (4.9, "0.00"), (5, "15.00"), (19.9, "15.00"), (20, "30.00"),
               (34.9, "30.00"), (35, "50.00"), (49.9, "50.00")]
        for km, attendu in cas:
            with self.subTest(km=km):
                self.assertEqual(prix_deplacement(km), Decimal(attendu))

    def test_au_dela_de_50_km_sur_devis(self):
        self.assertIsNone(prix_deplacement(50))
        self.assertIsNone(prix_deplacement(120))

    def test_montagne_puis_peage(self):
        # 30 € + 30 % = 39 €, puis + 6,40 € de péage
        self.assertEqual(prix_deplacement(25, montagne=True, peage_ar=Decimal("6.40")), Decimal("45.40"))

    def test_grille_modifiable(self):
        TrancheDeplacement.objects.filter(jusqu_a_km=20).update(prix=Decimal("18"))
        self.assertEqual(prix_deplacement(10), Decimal("18.00"))

    def test_site_sans_distance(self):
        c = Client.objects.create(nom="Martin Paul", type=Client.Type.PARTICULIER)
        self.assertIsNone(Site.objects.create(client=c).prix_deplacement())
