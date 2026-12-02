from datetime import timedelta
from decimal import Decimal

from django.contrib.auth.models import User
from django.test import TestCase
from django.utils import timezone

from clients.models import Client
from commandes.models import BonCommande, LigneBonCommande
from projets.forms import lire_duree
from projets.models import ModeleProjet, ModeleTache, Projet, SaisieTempsTache, Tache


def bon_commande():
    client = Client.objects.create(nom="Garage des Alpes", statut="client", email="garage@exemple.fr")
    bc = BonCommande.objects.create(client=client, objet="Refonte du réseau")
    for libelle, type_ in (("Switch UniFi 24 ports", "produit"), ("Installation et câblage sur place", "intervention"),
                           ("Paramétrage à distance", "service"), ("Supervision", "abonnement")):
        LigneBonCommande.objects.create(bon_commande=bc, libelle=libelle, type=type_, quantite=1,
                                        prix_unitaire=Decimal("100"))
    return bc


class ModeleTests(TestCase):
    def test_numero_et_modele_applique_avec_echeances(self):
        client = Client.objects.create(nom="Cabinet Martin", statut="client")
        debut = timezone.localdate()
        p = Projet.objects.create(nom="Réseau", client=client, date_debut=debut)
        self.assertEqual(p.numero, f"PRJ{debut.year}-001")
        self.assertEqual(Projet.objects.create(nom="Autre", client=client).numero, f"PRJ{debut.year}-002")
        m = ModeleProjet.objects.create(nom="Test")
        ModeleTache.objects.create(modele=m, titre="A", ordre=1, decalage_jours=0, estimation_min=30)
        ModeleTache.objects.create(modele=m, titre="B", ordre=2, decalage_jours=5)
        ModeleTache.objects.create(modele=m, titre="C", ordre=3)
        m.appliquer(p)
        a, b, c = p.taches.all()
        self.assertEqual((a.titre, a.echeance, a.estimation_min), ("A", debut, 30))
        self.assertEqual(b.echeance, debut + timedelta(days=5))
        self.assertIsNone(c.echeance)
        m.appliquer(p)  # à la suite, sans écraser
        self.assertEqual(list(p.taches.values_list("titre", flat=True)), ["A", "B", "C", "A", "B", "C"])

    def test_modeles_de_depart(self):
        self.assertTrue(ModeleProjet.objects.filter(nom="Installation réseau UniFi").exists())
        self.assertEqual(ModeleProjet.objects.get(nom="Départ d'un utilisateur").taches.count(), 4)

    def test_avancement_demarrage_et_temps(self):
        p = Projet.objects.create(nom="P", client=Client.objects.create(nom="X"))
        t1 = Tache.objects.create(projet=p, titre="1", estimation_min=60)
        Tache.objects.create(projet=p, titre="2", estimation_min=30)
        Tache.objects.create(projet=p, titre="annulée", statut="annulee", estimation_min=600)
        self.assertEqual((p.nb_taches, p.avancement, p.estimation_min), (2, 0, 90))
        t1.statut = Tache.Statut.FAITE
        t1.save(update_fields=["statut"])
        t1.refresh_from_db()
        self.assertIsNotNone(t1.faite_le)
        p.refresh_from_db()
        self.assertEqual(p.statut, Projet.Statut.EN_COURS)
        self.assertEqual(p.date_debut, timezone.localdate())
        self.assertEqual(p.avancement, 50)
        SaisieTempsTache.objects.create(tache=t1, duree_min=75)
        self.assertEqual(p.temps_passe_min, 75)
        t1.statut = Tache.Statut.A_FAIRE
        t1.save()
        t1.refresh_from_db()
        self.assertIsNone(t1.faite_le)

    def test_lire_duree(self):
        for texte, attendu in (("45", 45), ("45 min", 45), ("1h30", 90), ("1 h", 60), ("1,5 h", 90),
                               ("2.25h", 135), ("2h05", 125), ("abc", None), ("", None)):
            self.assertEqual(lire_duree(texte), attendu, texte)


class EcransTests(TestCase):
    def setUp(self):
        self.camille = User.objects.create_superuser("camille", "camille@exemple.fr", "x", first_name="Camille")
        self.client.force_login(self.camille)
        self.bc = bon_commande()

    def test_creation_depuis_le_bon_de_commande(self):
        page = self.client.get(f"/commandes/{self.bc.pk}/")
        self.assertContains(page, f"/projets/nouveau/?bc={self.bc.pk}")
        page = self.client.get(f"/projets/nouveau/?bc={self.bc.pk}")
        self.assertContains(page, "Refonte du réseau")
        modele = ModeleProjet.objects.get(nom="Installation réseau UniFi")
        r = self.client.post("/projets/nouveau/", {
            "nom": "Refonte du réseau", "client": self.bc.client.pk, "bon_commande": self.bc.pk,
            "responsable": self.camille.pk, "date_debut": "2026-12-07", "importer_lignes": "on",
            "modeles": [modele.pk]})
        p = Projet.objects.get()
        self.assertRedirects(r, f"/projets/{p.pk}/")
        titres = list(p.taches.values_list("titre", flat=True))
        self.assertEqual(titres[:2], ["Installation et câblage sur place", "Paramétrage à distance"])
        self.assertEqual(len(titres), 2 + modele.taches.count())
        self.assertEqual(p.taches.get(titre="Paramétrage à distance").etape, "À distance")
        page = self.client.get(f"/commandes/{self.bc.pk}/")
        self.assertContains(page, f"/projets/{p.pk}/")
        # Reprendre les lignes une 2e fois ne crée pas de doublon.
        self.client.post(f"/projets/{p.pk}/lignes-bc/")
        self.assertEqual(p.taches.count(), len(titres))

    def test_bc_d_un_autre_client_refuse(self):
        autre = Client.objects.create(nom="Autre")
        r = self.client.post("/projets/nouveau/", {"nom": "X", "client": autre.pk, "bon_commande": self.bc.pk})
        self.assertEqual(r.status_code, 200)
        self.assertFalse(Projet.objects.exists())

    def test_fiche_taches_kanban_et_temps(self):
        p = Projet.objects.create(nom="Réseau", client=self.bc.client, bon_commande=self.bc)
        self.client.post(f"/projets/{p.pk}/taches/ajouter/", {"titre": "Poser la baie", "etape": "Installation",
                                                              "assigne": self.camille.pk})
        t = Tache.objects.get()
        for vue in ("tableau", "liste"):
            page = self.client.get(f"/projets/{p.pk}/?vue={vue}")
            self.assertContains(page, "Poser la baie")
        # Glisser-déposer dans le tableau
        r = self.client.post(f"/projets/taches/{t.pk}/statut/", {"etape": "en_cours", "ordre": f"[{t.pk}]"},
                             HTTP_X_REQUESTED_WITH="fetch")
        self.assertEqual(r.json(), {"ok": True})
        t.refresh_from_db()
        self.assertEqual(t.statut, "en_cours")
        # Temps passé
        self.client.post(f"/projets/taches/{t.pk}/temps/", {"temps-date": "2026-12-01", "temps-duree": "1h30",
                                                            "temps-description": "Baie posée"})
        s = SaisieTempsTache.objects.get()
        self.assertEqual((s.duree_min, s.intervenant, s.description), (90, self.camille, "Baie posée"))
        self.assertContains(self.client.get(f"/projets/taches/{t.pk}/"), "1 h 30")
        self.assertContains(self.client.get("/projets/mes-taches/"), "Poser la baie")
        # Avec du temps saisi, « supprimer » annule la tâche.
        self.client.post(f"/projets/taches/{t.pk}/supprimer/")
        t.refresh_from_db()
        self.assertEqual(t.statut, "annulee")

    def test_terminer_avec_taches_ouvertes_refuse(self):
        p = Projet.objects.create(nom="Réseau", client=self.bc.client, statut="en_cours")
        Tache.objects.create(projet=p, titre="Reste")
        self.client.post(f"/projets/{p.pk}/statut/", {"statut": "termine"})
        p.refresh_from_db()
        self.assertEqual(p.statut, "en_cours")
        p.taches.update(statut="faite")
        self.client.post(f"/projets/{p.pk}/statut/", {"statut": "termine"})
        p.refresh_from_db()
        self.assertEqual((p.statut, p.termine_le), ("termine", timezone.localdate()))

    def test_modele_de_taches(self):
        r = self.client.post("/projets/modeles/nouveau/", {
            "nom": "Migration messagerie", "description": "", "actif": "on",
            "taches-TOTAL_FORMS": "3", "taches-INITIAL_FORMS": "0",
            "taches-0-titre": "Inventaire des boîtes", "taches-0-etape": "Préparation",
            "taches-0-estimation_min": "30", "taches-0-decalage_jours": "0", "taches-0-ordre": "1",
            "taches-1-titre": "Bascule MX", "taches-1-ordre": "2",
            "taches-2-titre": "", "taches-2-ordre": "0"})
        self.assertRedirects(r, "/projets/modeles/")
        m = ModeleProjet.objects.get(nom="Migration messagerie")
        self.assertEqual(list(m.taches.values_list("titre", flat=True)), ["Inventaire des boîtes", "Bascule MX"])
        self.assertContains(self.client.get("/projets/modeles/"), "Migration messagerie")


class DroitsTests(TestCase):
    def test_module_projet_reserve_au_groupe_it(self):
        from droits.models import GroupeAuthentik
        commercial = User.objects.create_user("ak-sales", password="x", is_staff=True)
        GroupeAuthentik.objects.get_or_create(nom="Sales")[0].membres.add(commercial)
        technicien = User.objects.create_user("ak-tech", password="x", is_staff=True)
        GroupeAuthentik.objects.get_or_create(nom="IT")[0].membres.add(technicien)
        self.client.force_login(commercial)
        self.assertEqual(self.client.get("/projets/").status_code, 403)
        self.assertEqual(self.client.get("/projets/mes-taches/").status_code, 403)
        self.client.force_login(technicien)
        self.assertContains(self.client.get("/projets/"), "Nouveau projet")


class ChronoTests(TestCase):
    """Le chrono des tickets (app `chrono`) consigne aussi le temps des tâches de projet."""

    def setUp(self):
        from django.apps import apps
        if not apps.is_installed("chrono"):
            self.skipTest("app chrono absente")
        self.camille = User.objects.create_superuser("camille", "camille@exemple.fr", "x")
        self.client.force_login(self.camille)
        p = Projet.objects.create(nom="Réseau", client=Client.objects.create(nom="X"))
        self.tache = Tache.objects.create(projet=p, titre="Poser la baie")

    def test_invitation_puis_saisie_a_l_arret(self):
        from chrono.models import Chrono
        page = self.client.get(f"/projets/taches/{self.tache.pk}/")
        self.assertContains(page, "cette tâche")
        self.client.post("/chrono/demarrer/", {"cible": f"projets.tache:{self.tache.pk}"})
        ch = Chrono.objects.get()
        self.client.post(f"/chrono/{ch.pk}/arreter/", {"minutes": "50", "description": "Baie posée"})
        s = SaisieTempsTache.objects.get()
        self.assertEqual((s.tache, s.duree_min, s.description, s.intervenant), (self.tache, 50, "Baie posée", self.camille))
        self.tache.refresh_from_db()
        self.assertEqual(self.tache.statut, "en_cours")
