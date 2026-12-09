"""Les écrans traduits s'affichent en anglais, sans erreur.

Avec PSA_I18N_RAPPORT=1, le test liste aussi les mots français restés dans les pages (aide à la
traduction ; il n'échoue pas pour autant)."""
import os
import re

from django.contrib.auth.models import User
from django.test import TestCase

from clients.models import Client, Contact, Contrat, Site, creer_grille_exemple
from commercial.models import Activite, Etape, LigneProposition, Opportunite, Piste, Proposition
from langues.models import PreferenceLangue

MOTS_FRANCAIS = re.compile(
    r"\b(le|la|les|des|du|une|est|sont|pour|avec|sans|dans|sur|aucun|aucune|modifier|enregistrer|"
    r"supprimer|nouveau|nouvelle|retour|rechercher|affaire|devis|relance|facture)\b|[éèêàùç]", re.I)


def texte_visible(html):
    html = re.sub(r"<(script|style|svg)\b.*?</\1>", " ", html, flags=re.S | re.I)
    return re.sub(r"<[^>]+>", " ", html)


class EcransEnAnglaisTests(TestCase):
    langue = "en-us"

    def setUp(self):
        self.camille = User.objects.create_user("camille", password="x", is_staff=True, is_superuser=True)
        PreferenceLangue.objects.create(user=self.camille, langue=self.langue)
        self.client.force_login(self.camille)
        creer_grille_exemple()
        self.c = Client.objects.create(nom="Duval Joinery", statut="client")
        self.site = Site.objects.create(client=self.c, commune="Valence", distance_ar_km=34, montagne=True)
        self.contact = Contact.objects.create(nom="Duval", prenom="Sophie")
        self.contact.clients.add(self.c)
        self.contrat = Contrat.objects.create(client=self.c, type="maintenance", debut="2026-01-01")
        self.o = Opportunite.objects.create(client=self.c, intitule="Network",
                                            etape=Etape.objects.filter(nature="en_cours").first(), montant_ht=1000)
        self.prop = Proposition.objects.create(opportunite=self.o)
        LigneProposition.objects.create(proposition=self.prop, libelle="Audit", quantite=1, prix_unitaire=650)
        self.piste = Piste.objects.create(nom="Request")
        self.action = Activite.objects.create(opportunite=self.o, objet="Call back")

    def adresses(self):
        c, o, p = self.c.pk, self.o.pk, self.prop.pk
        return ["/", "/clients/", "/clients/nouveau/", f"/clients/{c}/", f"/clients/{c}/modifier/",
                f"/clients/{c}/sites/nouveau/", f"/sites/{self.site.pk}/", "/contacts/", "/contacts/nouveau/",
                f"/contacts/{self.contact.pk}/", "/contrats/", "/contrats/nouveau/", f"/contrats/{self.contrat.pk}/",
                "/deplacements/", "/recherche/?q=duv", "/pipeline/", "/affaires/nouvelle/", f"/affaires/{o}/",
                f"/affaires/{o}/modifier/", f"/affaires/{o}/perdue/", "/pistes/", "/pistes/nouvelle/",
                f"/pistes/{self.piste.pk}/", "/propositions/", f"/propositions/{p}/",
                f"/propositions/{p}/modifier/", "/relances/", "/relances/nouvelle/", f"/relances/{self.action.pk}/",
                "/produits/", "/commandes/", "/facturation/"]

    def test_pages_en_anglais(self):
        rapport = []
        for url in self.adresses():
            with self.subTest(url=url):
                r = self.client.get(url)
                self.assertEqual(r.status_code, 200)
                self.assertContains(r, f'<html lang="{self.langue}">')
                self.assertContains(r, "Dashboard")
                if os.environ.get("PSA_I18N_RAPPORT"):
                    for ligne in texte_visible(r.content.decode()).splitlines():
                        if MOTS_FRANCAIS.search(ligne):
                            rapport.append(f"{url} : {ligne.strip()[:140]}")
        if rapport:
            print("\n".join(dict.fromkeys(rapport)))

    def test_montants_et_dates_a_l_americaine(self):
        r = self.client.get(f"/propositions/{self.prop.pk}/")
        self.assertContains(r, "€650")


class EcransEnAnglaisBritanniqueTests(EcransEnAnglaisTests):
    langue = "en-gb"

    def test_montants_et_dates_a_l_americaine(self):
        self.assertContains(self.client.get("/produits/"), "Catalogue")


class EcransSupportEnAnglaisTests(TestCase):
    """Support, projets, parc, documentation, prise en main et portail client en anglais."""
    langue = "en-us"
    HOTE_PORTAIL = {"HTTP_HOST": "support.exemple.fr"}

    def setUp(self):
        from projets.models import Projet, Tache
        from support.models import Ticket
        from support.tests.outils import donnees

        self.camille, self.pro, *_ = donnees()
        self.camille.is_superuser = True
        self.camille.save()
        PreferenceLangue.objects.create(user=self.camille, langue=self.langue)
        self.client.force_login(self.camille)
        self.ticket = Ticket.objects.create(client=self.pro, sujet="Printer down")
        self.projet = Projet.objects.create(nom="Network", client=self.pro)
        self.tache = Tache.objects.create(projet=self.projet, titre="Cabling")
        self.contrat = Contrat.objects.create(client=self.pro, type="maintenance", debut="2026-01-01")

    def adresses(self):
        n, c = self.ticket.numero, self.pro.pk
        return ["/support/", "/support/nouveau/", f"/support/{n}/", "/support/aide/", "/support/aide/nouveau/",
                "/support/rapports/", "/support/problemes/", "/support/problemes/nouveau/",
                "/projets/", "/projets/nouveau/", "/projets/mes-taches/", "/projets/modeles/",
                "/projets/modeles/nouveau/", f"/projets/{self.projet.pk}/", f"/projets/taches/{self.tache.pk}/",
                f"/clients/{c}/parc/", f"/contrats/{self.contrat.pk}/perimetre/", "/documentation/",
                "/documentation/journal/"]

    def rapporter(self, r, url, rapport):
        if os.environ.get("PSA_I18N_RAPPORT"):
            for ligne in texte_visible(r.content.decode()).splitlines():
                if MOTS_FRANCAIS.search(ligne):
                    rapport.append(f"{url} : {ligne.strip()[:140]}")

    def test_pages_en_anglais(self):
        rapport = []
        for url in self.adresses():
            with self.subTest(url=url):
                r = self.client.get(url)
                self.assertEqual(r.status_code, 200)
                self.assertContains(r, f'<html lang="{self.langue}">')
                self.rapporter(r, url, rapport)
        if rapport:
            print("\n".join(dict.fromkeys(rapport)))

    def test_portail_public_en_anglais(self):
        rapport = []
        self.client.logout()
        self.client.cookies["psa_langue"] = self.langue
        with self.settings(ALLOWED_HOSTS=["support.exemple.fr", "testserver"]):
            for url in ["/connexion/", "/demande-sans-compte/", "/inscription/"]:
                with self.subTest(url=url):
                    r = self.client.get(url, **self.HOTE_PORTAIL)
                    self.assertEqual(r.status_code, 200)
                    self.assertContains(r, f'<html lang="{self.langue}">')
                    self.rapporter(r, url, rapport)
            self.assertContains(self.client.get("/demande-sans-compte/", **self.HOTE_PORTAIL), "Report an issue")
        if rapport:
            print("\n".join(dict.fromkeys(rapport)))


class EcransSupportEnAnglaisBritanniqueTests(EcransSupportEnAnglaisTests):
    langue = "en-gb"


class EcransReglagesEnAnglaisTests(TestCase):
    """Réglages en anglais : droits d'accès, intégrations (liste et fiche de chaque connecteur), importation."""
    langue = "en-us"

    def setUp(self):
        self.camille = User.objects.create_user("camille", password="x", is_staff=True, is_superuser=True)
        PreferenceLangue.objects.create(user=self.camille, langue=self.langue)
        self.client.force_login(self.camille)

    def adresses(self):
        from integrations.registre import classes

        from installation.catalogue import ETAPES

        codes = [c.code for c in classes()]
        return (["/reglages/droits/", "/reglages/integrations/", "/reglages/integrations/?onglet=actifs",
                 "/reglages/importation/", "/reglages/installation/", "/reglages/installation/fin/"]
                + [f"/reglages/integrations/{code}/" for code in codes]
                + [f"/reglages/installation/{e.code}/" for e in ETAPES])

    def test_pages_en_anglais(self):
        rapport = []
        for url in self.adresses():
            with self.subTest(url=url):
                r = self.client.get(url)
                self.assertEqual(r.status_code, 200)
                self.assertContains(r, f'<html lang="{self.langue}">')
                if os.environ.get("PSA_I18N_RAPPORT"):
                    for ligne in texte_visible(r.content.decode()).splitlines():
                        if MOTS_FRANCAIS.search(ligne):
                            rapport.append(f"{url} : {ligne.strip()[:140]}")
        if rapport:
            print("\n".join(dict.fromkeys(rapport)))

    def test_fiche_connecteur_traduite(self):
        r = self.client.get("/reglages/integrations/datto/")
        self.assertContains(r, "Test connection")
        self.assertContains(r, "Create tickets from alerts")
        self.assertNotContains(r, "Tester la connexion")


class EcransReglagesEnAnglaisBritanniqueTests(EcransReglagesEnAnglaisTests):
    langue = "en-gb"
