"""Parc des clients et périmètre des contrats MSP."""
from datetime import date, timedelta
from unittest import mock, skipUnless

from django.apps import apps

from django.contrib.auth.models import User
from django.test import TestCase
from django.utils import timezone

from clients.models import Client, Contact, Contrat
from droits.models import GroupeAuthentik
from integrations.models import Integration, JournalSynchro, LienExterne
from integrations_datto.models import AppareilDatto
from integrations_mosyle.models import AppareilMosyle
from parc import services, sources
from parc.models import Appareil, Perimetre, ServiceCouvert, SourceAppareil, UtilisateurCouvert
from parc.sources import Releve


def releve(source, ident, client, serie="", nom="", type_="ordinateur", email="", **autres):
    return Releve(source=source, id_source=ident, client_id=client.pk, type=type_, nom=nom, numero_serie=serie,
                  utilisateur_email=email, **autres)


class Base(TestCase):
    def setUp(self):
        self.client_a = Client.objects.create(nom="Menuiserie Duval", statut="client")
        self.autre = Client.objects.create(nom="Cabinet Morel", statut="client")
        self.sophie = Contact.objects.create(nom="Duval", prenom="Sophie", email="Sophie@duval.fr")
        self.sophie.clients.add(self.client_a)
        self.julien = Contact.objects.create(nom="Morel", prenom="Julien", email="julien@duval.fr")
        self.julien.clients.add(self.client_a)
        self.aujourdhui = timezone.localdate()

    def msp(self, client=None, debut=None, fin=None, **reglages):
        c = Contrat.objects.create(client=client or self.client_a, type=Contrat.Type.MAINTENANCE,
                                   intitule="Infogérance", debut=debut or self.aujourdhui - timedelta(days=30), fin=fin)
        Perimetre.objects.create(contrat=c, **reglages)
        return c

    def consolider(self, releves, clients=None):
        with mock.patch("parc.services.tous_les_releves", return_value=releves):
            return services.consolider(clients)


class SourcesTests(Base):
    def test_types(self):
        self.assertEqual(sources.type_apple("mac", "MacBook Air"), "ordinateur")
        self.assertEqual(sources.type_apple("ios", "iPhone 15"), "mobile")
        self.assertEqual(sources.type_apple("ios", "iPad Pro"), "tablette")
        self.assertEqual(sources.type_apple("tvos", "Apple TV 4K"), "autre")
        self.assertEqual(sources.type_datto("Server", "Server"), "serveur")
        self.assertEqual(sources.type_datto("Network Device", ""), "reseau")
        self.assertEqual(sources.type_datto("Printer", ""), "imprimante")
        self.assertEqual(sources.type_datto("Desktop", "Laptop"), "ordinateur")
        self.assertEqual(sources.type_intune("Android", "Galaxy Tab S9"), "tablette")
        self.assertEqual(sources.type_intune("Windows", "Latitude"), "ordinateur")

    def test_lecture_mosyle_et_datto(self):
        AppareilMosyle.objects.create(client=self.client_a, udid="U1", numero_serie="C02X", nom="Mac de Sophie",
                                      systeme="mac", version_systeme="15.2", utilisateur_email="sophie@duval.fr")
        site = LienExterne.objects.create(integration="datto", genre="site", id_externe="s1", client=self.client_a)
        orphelin = LienExterne.objects.create(integration="datto", genre="site", id_externe="s2")
        AppareilDatto.objects.create(uid="d1", site=site, nom_hote="SRV-01", categorie="Server", type="Server")
        AppareilDatto.objects.create(uid="d2", site=orphelin, nom_hote="PC-X", categorie="Desktop")
        lus = list(sources.tous_les_releves())
        self.assertEqual({(r.source, r.id_source, r.type) for r in lus},
                         {("mosyle", "U1", "ordinateur"), ("datto", "d1", "serveur")})
        mac = next(r for r in lus if r.source == "mosyle")
        self.assertEqual((mac.systeme, mac.utilisateur_email), ("macOS 15.2", "sophie@duval.fr"))


@skipUnless(apps.is_installed("integrations_jamf") and apps.is_installed("integrations_intune"),
            "Connecteurs Jamf et Intune pas encore livrés (PR 49)")
class SourcesJamfIntuneTests(Base):
    def test_lecture(self):
        from integrations_intune.models import AppareilIntune
        from integrations_jamf.models import AppareilJamf
        site = LienExterne.objects.create(integration="jamf", genre="site", id_externe="1", client=self.client_a)
        AppareilJamf.objects.create(uid="c-1", site=site, type="ordinateur", nom="MBP", numero_serie="J1",
                                    utilisateur_email="sophie@duval.fr")
        AppareilJamf.objects.create(uid="m-2", site=site, type="mobile", nom="iPad accueil", modele="iPad Air",
                                    numero_serie="J2")
        AppareilJamf.objects.create(uid="m-3", site=None, type="mobile", nom="Orphelin")
        loc = LienExterne.objects.create(integration="intune", genre="locataire", id_externe="t", client=self.autre)
        AppareilIntune.objects.create(uid="i1", locataire=loc, nom="PC-01", systeme="Windows", numero_serie="W1")
        lus = {(r.source, r.id_source, r.type, r.client_id) for r in sources.tous_les_releves()}
        self.assertEqual(lus, {("jamf", "c-1", "ordinateur", self.client_a.pk),
                               ("jamf", "m-2", "tablette", self.client_a.pk),
                               ("intune", "i1", "ordinateur", self.autre.pk)})


class ConsolidationTests(Base):
    def test_un_appareil_par_numero_de_serie_et_contact_par_email(self):
        bilan = self.consolider([
            releve("mosyle", "U1", self.client_a, "c02x ", "Mac de Sophie", email="sophie@DUVAL.fr", modele="MacBook Air"),
            releve("intune", "I1", self.client_a, "C02X", "MAC-SOPHIE", modele="Apple MacBook"),
            releve("mosyle", "U2", self.client_a, "F17Y", "iPhone de Julien", "mobile", email="inconnu@duval.fr"),
        ])
        self.assertEqual(bilan["ajoutes"], 2)
        mac = Appareil.objects.get(numero_serie="C02X")
        self.assertEqual(mac.nom, "Mac de Sophie")  # Mosyle passe avant Intune
        self.assertEqual(mac.modele, "MacBook Air")
        self.assertEqual(sorted(mac.libelles_sources), ["Intune", "Mosyle"])
        self.assertEqual(mac.contact, self.sophie)
        self.assertIsNone(Appareil.objects.get(numero_serie="F17Y").contact)

    def test_datto_sans_numero_de_serie_reconnu_par_son_nom(self):
        self.consolider([releve("mosyle", "U1", self.client_a, "C02X", "MAC-SOPHIE"),
                         releve("datto", "D1", self.client_a, "", "mac-sophie")])
        self.assertEqual(Appareil.objects.count(), 1)
        self.consolider([releve("mosyle", "U1", self.client_a, "C02X", "MAC-SOPHIE"),
                         releve("datto", "D1", self.client_a, "", "mac-sophie")])
        self.assertEqual(Appareil.objects.count(), 1)
        self.assertEqual(SourceAppareil.objects.count(), 2)

    def test_retire_quand_plus_remonte_mais_pas_les_saisis_a_la_main(self):
        Appareil.objects.create(client=self.client_a, nom="Imprimante accueil", type="imprimante", saisi_a_la_main=True)
        self.consolider([releve("mosyle", "U1", self.client_a, "C02X", "Mac")])
        bilan = self.consolider([])
        self.assertEqual(bilan["retires"], 1)
        self.assertIsNotNone(Appareil.objects.get(numero_serie="C02X").retire_le)
        self.assertIsNone(Appareil.objects.get(nom="Imprimante accueil").retire_le)
        bilan = self.consolider([releve("mosyle", "U1", self.client_a, "C02X", "Mac")])
        self.assertEqual(bilan["revenus"], 1)
        self.assertIsNone(Appareil.objects.get(numero_serie="C02X").retire_le)

    def test_changement_de_client(self):
        self.consolider([releve("mosyle", "U1", self.client_a, "C02X", "Mac")])
        self.consolider([releve("mosyle", "U1", self.autre, "C02X", "Mac")])
        self.assertEqual(Appareil.objects.get(client=self.autre).sources.count(), 1)
        self.assertIsNotNone(Appareil.objects.get(client=self.client_a).retire_le)

    def test_consolider_un_seul_client_ne_touche_pas_les_autres(self):
        self.consolider([releve("mosyle", "U1", self.client_a, "A1", "Mac"),
                         releve("mosyle", "U2", self.autre, "B1", "Mac")])
        self.consolider([releve("mosyle", "U2", self.autre, "B1", "Mac")], clients=[self.autre])
        self.assertIsNone(Appareil.objects.get(numero_serie="A1").retire_le)

    def test_contact_choisi_a_la_main_garde(self):
        self.consolider([releve("mosyle", "U1", self.client_a, "C02X", "Mac", email="sophie@duval.fr")])
        Appareil.objects.update(contact=self.julien, contact_choisi=True)
        self.consolider([releve("mosyle", "U1", self.client_a, "C02X", "Mac", email="sophie@duval.fr")])
        self.assertEqual(Appareil.objects.get().contact, self.julien)


class ContratsTests(Base):
    def test_rattachement_automatique_et_exclusions(self):
        Contrat.objects.create(client=self.client_a, type=Contrat.Type.REGIE, debut=self.aujourdhui)  # pas MSP
        contrat = self.msp()
        Appareil.objects.create(client=self.client_a, nom="Perso", saisi_a_la_main=True, exclu=True)
        self.consolider([releve("mosyle", "U1", self.client_a, "A1", "Mac", email="sophie@duval.fr"),
                         releve("mosyle", "U2", self.client_a, "A2", "iPhone", "mobile", email="sophie@duval.fr"),
                         releve("mosyle", "U3", self.client_a, "A3", "iPad", "tablette")])
        self.assertEqual(contrat.appareils_couverts.count(), 3)
        c = services.compteurs(contrat)
        self.assertEqual((c["appareils"], c["utilisateurs"]), (3, 1))
        self.assertEqual(c["par_type"], [("Ordinateur", 1), ("Téléphone", 1), ("Tablette", 1)])
        self.assertEqual(services.non_couverts(self.client_a), [])

    def test_mode_manuel(self):
        contrat = self.msp(auto_appareils=False)
        self.consolider([releve("mosyle", "U1", self.client_a, "A1", "Mac")])
        self.assertEqual(contrat.appareils_couverts.count(), 0)
        self.assertEqual(len(services.non_couverts(self.client_a)), 1)

    def test_nouveau_contrat_reprend_les_appareils_d_un_contrat_termine(self):
        ancien = self.msp(debut=date(2025, 1, 1), fin=self.aujourdhui - timedelta(days=1))
        self.consolider([releve("mosyle", "U1", self.client_a, "A1", "Mac")])
        self.assertEqual(Appareil.objects.get().contrat, None)  # l'ancien n'est plus en cours
        Appareil.objects.update(contrat=ancien)
        nouveau = self.msp(debut=self.aujourdhui)
        services.rattacher_aux_contrats(self.client_a)
        self.assertEqual(Appareil.objects.get().contrat, nouveau)

    def test_utilisateurs_automatiques(self):
        contrat = self.msp()
        self.consolider([releve("mosyle", "U1", self.client_a, "A1", "Mac", email="sophie@duval.fr")])
        u = UtilisateurCouvert.objects.get(contrat=contrat)
        self.assertEqual((u.contact, u.origine), (self.sophie, "auto"))
        # Appareil sorti du contrat : l'utilisateur ajouté automatiquement s'en va.
        Appareil.objects.update(contrat=None, exclu=True)
        services.compter_utilisateurs(contrat)
        self.assertFalse(UtilisateurCouvert.objects.exists())


class EcransTests(Base):
    def setUp(self):
        super().setUp()
        self.camille = User.objects.create_user("camille", password="x", is_staff=True)
        GroupeAuthentik.objects.get_or_create(nom="Sales")[0].membres.add(self.camille)
        self.tech = User.objects.create_user("tech", password="x", is_staff=True)
        self.client.force_login(self.camille)
        self.contrat = Contrat.objects.create(client=self.client_a, type=Contrat.Type.MAINTENANCE,
                                              intitule="Infogérance", debut=self.aujourdhui)

    def test_definir_le_perimetre_et_gerer(self):
        self.consolider([releve("mosyle", "U1", self.client_a, "A1", "Mac", email="sophie@duval.fr"),
                         releve("mosyle", "U2", self.client_a, "A2", "iPhone", "mobile")])
        url = f"/contrats/{self.contrat.pk}/perimetre/"
        r = self.client.get(url)
        self.assertContains(r, "Définir le périmètre MSP")
        self.client.post(url, {"action": "activer"})
        self.assertEqual(self.contrat.appareils_couverts.count(), 2)
        r = self.client.get(url)
        self.assertContains(r, "Appareils couverts")
        self.assertContains(r, "Sophie Duval")

        iphone = Appareil.objects.get(numero_serie="A2")
        self.client.post(url, {"action": "retirer", "appareil": [iphone.pk]})
        iphone.refresh_from_db()
        self.assertEqual((iphone.contrat, iphone.exclu), (None, True))
        services.rattacher_aux_contrats(self.client_a)
        iphone.refresh_from_db()
        self.assertIsNone(iphone.contrat)  # ne revient pas seul
        self.client.post(url, {"action": "rattacher", "appareil": [iphone.pk]})
        iphone.refresh_from_db()
        self.assertEqual((iphone.contrat, iphone.exclu), (self.contrat, False))

        self.client.post(url, {"action": "ajouter_utilisateur", "contact": self.julien.pk})
        self.client.post(url, {"action": "ajouter_service", "libelle": "Microsoft 365 Business Premium", "quantite": 12})
        self.client.post(url, {"action": "ajouter_service", "libelle": "Sauvegarde", "quantite": 0})  # refusé
        c = services.compteurs(self.contrat)
        self.assertEqual((c["utilisateurs"], c["services"], c["lignes_services"]), (2, 12, 1))

        auto = UtilisateurCouvert.objects.get(contact=self.sophie)
        self.client.post(url, {"action": "retirer_utilisateur", "utilisateur": auto.pk})
        services.rattacher_aux_contrats(self.client_a)
        self.assertTrue(UtilisateurCouvert.objects.get(contact=self.sophie).exclu)  # reste exclu

        s = ServiceCouvert.objects.get()
        self.client.post(url, {"action": "quantite_service", "service": s.pk, "quantite": "15"})
        s.refresh_from_db()
        self.assertEqual(s.quantite, 15)

        self.client.post(url, {"action": "reglages", "auto_utilisateurs": "1"})
        self.assertFalse(Perimetre.objects.get().auto_appareils)
        self.client.post(url, {"action": "desactiver"})
        self.assertFalse(Perimetre.objects.exists())
        self.assertEqual(self.contrat.appareils_couverts.count(), 0)

    def test_perimetre_reserve_au_commerce(self):
        self.client.force_login(self.tech)
        r = self.client.get(f"/contrats/{self.contrat.pk}/perimetre/")
        self.assertEqual(r.status_code, 403)
        r = self.client.get(f"/clients/{self.client_a.pk}/parc/")
        self.assertEqual(r.status_code, 200)

    def test_parc_du_client_et_fiche(self):
        Perimetre.objects.create(contrat=self.contrat, auto_appareils=False)
        self.consolider([releve("mosyle", "U1", self.client_a, "A1", "Mac de Léa", email="lea@duval.fr",
                                utilisateur="Léa Martin")])
        r = self.client.get(f"/clients/{self.client_a.pk}/parc/")
        self.assertContains(r, "Mac de Léa")
        self.assertContains(r, "hors de tout contrat")
        self.assertContains(r, "Créer le contact")
        r = self.client.get(f"/clients/{self.client_a.pk}/")
        self.assertContains(r, 'id="parc"')
        self.assertContains(r, "1 hors de tout contrat")
        self.assertContains(r, "MSP</a> · 0 utilisateur")
        r = self.client.get("/contrats/")
        self.assertContains(r, "0 util. · 0 app.")

        a = Appareil.objects.get()
        self.client.post(f"/clients/{self.client_a.pk}/parc/{a.pk}/contact/")
        a.refresh_from_db()
        self.assertEqual((a.contact.prenom, a.contact.nom, a.contact.email), ("Léa", "Martin", "lea@duval.fr"))
        self.assertIn(self.client_a, a.contact.clients.all())

    def test_ajout_a_la_main(self):
        r = self.client.post(f"/clients/{self.client_a.pk}/parc/ajouter/", {
            "type": "imprimante", "nom": "Imprimante accueil", "numero_serie": "xr-12", "contact": ""})
        self.assertEqual(r.status_code, 302)
        a = Appareil.objects.get()
        self.assertTrue(a.saisi_a_la_main)
        self.assertEqual(a.numero_serie, "XR-12")
        r = self.client.post(f"/clients/{self.client_a.pk}/parc/ajouter/", {"type": "autre", "numero_serie": "XR-12"})
        self.assertContains(r, "déjà un appareil avec ce numéro de série")


class SignalTests(Base):
    def test_consolidation_apres_synchro_mosyle(self):
        AppareilMosyle.objects.create(client=self.client_a, udid="U1", numero_serie="C02X", nom="Mac", systeme="mac")
        integration = Integration.objects.create(code="mosyle", active=True)
        j = JournalSynchro.objects.create(integration=integration, action="appareils")
        self.assertFalse(Appareil.objects.exists())  # synchro pas finie
        j.statut, j.fin = "ok", timezone.now()
        j.save()
        self.assertEqual(Appareil.objects.get().numero_serie, "C02X")

    def test_echec_de_synchro_ne_consolide_pas(self):
        AppareilMosyle.objects.create(client=self.client_a, udid="U1", numero_serie="C02X", nom="Mac", systeme="mac")
        integration = Integration.objects.create(code="mosyle", active=True)
        j = JournalSynchro.objects.create(integration=integration, action="appareils")
        j.statut, j.fin = "erreur", timezone.now()
        j.save()
        self.assertFalse(Appareil.objects.exists())
