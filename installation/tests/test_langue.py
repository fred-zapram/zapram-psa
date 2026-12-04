"""Langue de l'installation choisie dans l'assistant, et données de départ dans cette langue."""
import importlib

from django.contrib.auth.models import User
from django.test import TestCase, override_settings
from django.utils import translation

from catalogue.models import Article
from commercial.models import Etape
from config import theme
from installation.models import Installation
from langues import donnees_depart
from langues.services import langue_documents, langue_installation
from projets.models import ModeleProjet, ModeleTache
from support.models import Categorie, PolitiqueSLA, RegleAutomatique, ReponseType


class Base(TestCase):
    def setUp(self):
        theme._lire.cache_clear()
        self.admin = User.objects.create_user("admin", password="x", is_staff=True, is_superuser=True)
        self.client.force_login(self.admin)

    def choisir(self, langue):
        return self.client.post("/reglages/installation/societe/",
                                {"langue": langue, "societe_nom": "Exemple SARL", "sigle": "", "devise": "EUR"})


class LangueInstallationTests(Base):
    @override_settings(PSA_LANGUE="fr")
    def test_le_choix_de_l_assistant_l_emporte_sur_psa_langue(self):
        self.assertEqual(langue_installation(), "fr")
        self.choisir("en-gb")
        self.assertEqual(Installation.objects.get().langue, "en-gb")
        self.assertEqual(langue_installation(), "en-gb")
        self.assertEqual(langue_documents(), "en-gb")

    @override_settings(PSA_LANGUE="en-us")
    def test_sans_choix_psa_langue(self):
        Installation.objects.create(pk=1, societe_nom="X")
        self.assertEqual(langue_installation(), "en-us")

    def test_l_etape_suivante_s_affiche_dans_la_langue_choisie(self):
        r = self.choisir("en-us")
        self.assertRedirects(r, "/reglages/installation/charte/")
        r = self.client.get("/reglages/installation/charte/")
        self.assertContains(r, '<html lang="en-us">')
        self.assertContains(r, "Brand identity")

    def test_une_preference_personnelle_reste_prioritaire(self):
        from langues.models import PreferenceLangue
        PreferenceLangue.objects.create(user=self.admin, langue="fr")
        self.choisir("en-us")
        self.assertContains(self.client.get("/reglages/installation/charte/"), '<html lang="fr">')

    def test_premiere_etape_propose_les_langues(self):
        r = self.client.get("/reglages/installation/societe/")
        for libelle in ("Français", "English (UK)", "English (US)"):
            self.assertContains(r, libelle)


class DonneesDepartTests(Base):
    def test_listes_identiques_aux_migrations(self):
        def module(nom):
            return importlib.import_module(nom)
        self.assertEqual([n for n, *_ in module("commercial.migrations.0002_etapes_par_defaut").ETAPES],
                         donnees_depart.ETAPES)
        support = module("support.migrations.0002_reglages_initiaux")
        self.assertEqual([n for _p, n, *_ in support.SLA], donnees_depart.SLA)
        self.assertEqual([x for k, v in support.CATEGORIES.items() for x in [k, *v]], donnees_depart.CATEGORIES)
        self.assertEqual(support.REPONSES, [tuple(x) for x in donnees_depart.REPONSES])
        projets = module("projets.migrations.0002_modeles_de_depart").MODELES
        self.assertEqual([(n, d) for n, (d, _t) in projets.items()], donnees_depart.MODELES_PROJETS)
        self.assertEqual([t for _d, taches in projets.values() for _e, t, *_ in taches], donnees_depart.TACHES)
        articles = module("facturation.migrations.0002_factures_tickets").ARTICLES
        self.assertEqual({r: (l, d) for r, l, d in articles}, donnees_depart.ARTICLES)

    def test_choisir_l_anglais_traduit_les_donnees_intactes(self):
        Etape.objects.filter(nom="Négociation").update(nom="Négo maison")  # modifiée : on n'y touche pas
        self.choisir("en-us")
        noms = list(Etape.objects.order_by("ordre").values_list("nom", flat=True))
        self.assertEqual(noms, ["Discovery", "Qualification", "Proposal sent", "Négo maison", "Won", "Lost"])
        self.assertTrue(PolitiqueSLA.objects.filter(nom="Urgent: 1 hr / 4 hrs").exists())
        self.assertTrue(Categorie.objects.filter(nom="Suspicious email", parent__nom="Security").exists())
        regle = RegleAutomatique.objects.get(nom="Hacking or ransomware: urgent")
        self.assertIn("ransomware", regle.si_mots)
        self.assertEqual(regle.etiquette, "security")
        reponse = ReponseType.objects.get(titre="Request for details")
        self.assertTrue(reponse.texte.startswith("Hello {prenom},"))
        self.assertTrue(ModeleProjet.objects.filter(nom="New user onboarding").exists())
        self.assertTrue(ModeleTache.objects.filter(titre="Hand over the computer and set up MFA",
                                                   etape="Computer").exists())
        self.assertEqual(Article.objects.get(reference="SUPPORT-DISTANCE").libelle, "Remote IT support")
        self.assertFalse(Etape.objects.filter(nom="Découverte").exists())

    def test_retour_au_francais(self):
        self.choisir("en-gb")
        self.choisir("fr")
        self.assertTrue(Etape.objects.filter(nom="Découverte").exists())
        self.assertTrue(ReponseType.objects.filter(titre="Demande de précisions").exists())
        self.assertEqual(Article.objects.get(reference="SUPPORT-SUR-PLACE").libelle,
                         "Intervention informatique sur place")

    def test_pas_de_changement_si_la_langue_ne_change_pas(self):
        self.choisir("fr")
        Etape.objects.filter(nom="Découverte").update(nom="Discovery")  # saisi tel quel par l'utilisateur
        self.choisir("fr")
        self.assertTrue(Etape.objects.filter(nom="Discovery").exists())

    def test_adapter_rend_le_nombre_de_textes_changes(self):
        self.assertGreater(donnees_depart.adapter("en-us"), 40)
        self.assertEqual(donnees_depart.adapter("en-us"), 0)
        with translation.override("fr"):
            self.assertGreater(donnees_depart.adapter("fr"), 40)
