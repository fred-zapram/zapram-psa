import hashlib
import hmac
import json
from datetime import timedelta
from decimal import Decimal
from unittest import mock

from django.contrib.auth.models import User
from django.core import mail
from django.test import TestCase, override_settings
from django.utils import timezone

from catalogue.models import Article
from clients.models import Client, Contact, Site
from commandes import agenda
from commandes.models import BonCommande, LigneBonCommande, RendezVous
from commercial.models import Activite, Etape, LigneProposition, Opportunite, Proposition

SECRET = "secret-de-test"


def devis(client=None, lignes=()):
    client = client or Client.objects.create(nom="Garage des Alpes", statut="prospect", email="garage@exemple.fr")
    o = Opportunite.objects.create(client=client, intitule="Réseau du garage",
                                   etape=Etape.objects.filter(nature="en_cours").first())
    p = Proposition.objects.create(opportunite=o, objet="Refonte du réseau")
    for libelle, qte, prix, recurrent in lignes:
        LigneProposition.objects.create(proposition=p, libelle=libelle, quantite=qte,
                                        prix_unitaire=prix, recurrent=recurrent)
    return p


LIGNES = [
    ("Switch UniFi 24 ports", 2, Decimal("400"), False),
    ("Installation et câblage sur place", 1, Decimal("450"), False),
    ("Paramétrage à distance", 3, Decimal("70"), False),
    ("Supervision", 1, Decimal("49"), True),
]


class CreationAutomatiqueTests(TestCase):
    def setUp(self):
        Article.objects.create(libelle="Switch UniFi 24 ports", type="produit", fournisseur="TD SYNNEX",
                               reference_fabricant="USW-24")

    def test_devis_accepte_cree_un_bc_brouillon_avec_les_lignes(self):
        p = devis(lignes=LIGNES)
        p.marquer(Proposition.Statut.ENVOYEE)
        self.assertFalse(BonCommande.objects.exists())
        p.marquer(Proposition.Statut.ACCEPTEE)
        bc = BonCommande.objects.get()
        self.assertEqual(bc.proposition, p)
        self.assertEqual(bc.client, p.opportunite.client)
        self.assertEqual(bc.statut, "brouillon")
        self.assertTrue(bc.numero.startswith(f"BC{timezone.localdate().year}-"))
        types = {l.libelle: (l.type, l.approvisionnement) for l in bc.lignes.all()}
        self.assertEqual(types["Switch UniFi 24 ports"], ("produit", "a_commander"))
        self.assertEqual(types["Installation et câblage sur place"], ("intervention", "non_requis"))
        self.assertEqual(types["Paramétrage à distance"], ("service", "non_requis"))
        self.assertEqual(types["Supervision"], ("abonnement", "non_requis"))
        switch = bc.lignes.get(type="produit")
        self.assertEqual((switch.fournisseur, switch.reference_fournisseur), ("TD SYNNEX", "USW-24"))
        self.assertEqual(bc.total_ponctuel, Decimal("1460.00"))
        self.assertEqual(bc.total_mensuel, Decimal("49.00"))
        self.assertTrue(bc.besoin_rdv)
        objets = list(Activite.objects.values_list("objet", flat=True))
        self.assertIn(f"Prendre rendez-vous pour le bon de commande {bc.numero}", objets)
        self.assertIn(f"Commander le matériel du bon de commande {bc.numero}", objets)

    def test_idempotent(self):
        p = devis(lignes=LIGNES)
        p.marquer(Proposition.Statut.ACCEPTEE)
        p.save()
        p.marquer(Proposition.Statut.ACCEPTEE)
        self.assertEqual(BonCommande.objects.count(), 1)
        self.assertEqual(Activite.objects.filter(objet__startswith="Prendre rendez-vous").count(), 1)

    def test_remise_reprise_si_le_devis_en_a(self):
        p = devis(lignes=[("Audit", 1, Decimal("1000"), False)])
        ligne = p.lignes.get()
        ligne.remise = Decimal("10")  # champ ajouté par une autre évolution des devis
        valeurs = LigneBonCommande.depuis_ligne_devis(ligne)
        self.assertEqual(valeurs["remise"], Decimal("10"))
        l = LigneBonCommande(quantite=1, prix_unitaire=Decimal("1000"), remise=Decimal("10"))
        self.assertEqual(l.total, Decimal("900.00"))

    def test_signature_recopiee(self):
        p = devis(lignes=LIGNES)
        from integrations_docuseal.models import Signature
        Signature.objects.create(proposition=p, statut="signee", signee_le=timezone.now(),
                                 signataire_nom="Jean Martin")
        p.refresh_from_db()
        bc, cree = BonCommande.depuis_devis(p)
        self.assertTrue(cree)
        self.assertEqual(bc.signataire, "Jean Martin")
        self.assertIsNotNone(bc.signe_le)

    def test_sans_intervention_pas_de_rdv(self):
        p = devis(lignes=[("Paramétrage à distance", 1, Decimal("70"), False)])
        p.marquer(Proposition.Statut.ACCEPTEE)
        bc = BonCommande.objects.get()
        self.assertFalse(bc.besoin_rdv)
        self.assertFalse(Activite.objects.filter(type="rdv").exists())


@override_settings(CALDIY_URL="https://cal.exemple.fr", CALDIY_TYPE_RDV="camillemartin/intervention",
                   CALDIY_WEBHOOK_SECRET=SECRET, NEXTCLOUD_URL="", EMAIL_BACKEND="django.core.mail.backends.locmem.EmailBackend")
class RendezVousTests(TestCase):
    def setUp(self):
        self.camille = User.objects.create_superuser("camille", "camille@exemple.fr", "x", first_name="Camille", last_name="Martin")
        self.client.force_login(self.camille)
        self.societe = Client.objects.create(nom="Garage des Alpes", statut="client", email="garage@exemple.fr")
        Site.objects.create(client=self.societe, adresse="3 rue du Lac", code_postal="26000", commune="Valence")
        self.contact = Contact.objects.create(prenom="Jean", nom="Martin", email="jean@exemple.fr")
        self.contact.clients.add(self.societe)
        p = devis(self.societe, LIGNES)
        p.opportunite.contact = self.contact
        p.opportunite.save()
        p.marquer(Proposition.Statut.ACCEPTEE)
        self.bc = BonCommande.objects.get()

    def test_lien_prerempli(self):
        lien = agenda.lien_reservation(self.bc)
        self.assertTrue(lien.startswith("https://cal.exemple.fr/camillemartin/intervention?"))
        self.assertIn("email=jean%40exemple.fr", lien)
        self.assertIn(f"metadata%5Bbon_commande%5D={self.bc.numero}", lien)
        self.assertIn("name=Jean+Martin", lien)

    def test_envoyer_le_lien(self):
        url = f"/commandes/{self.bc.pk}/rdv/proposer/"
        page = self.client.get(url)
        self.assertContains(page, "cal.exemple.fr")
        message = page.context["form"].initial["message"]
        self.assertIn("Bonjour Jean,", message)
        r = self.client.post(url, {"destinataire": "jean@exemple.fr", "message": message})
        self.assertRedirects(r, f"/commandes/{self.bc.pk}/")
        self.assertEqual(len(mail.outbox), 1)
        self.assertEqual(mail.outbox[0].to, ["jean@exemple.fr"])
        self.assertEqual(mail.outbox[0].reply_to, ["camille@exemple.fr"])
        self.bc.refresh_from_db()
        self.assertIsNotNone(self.bc.rdv_propose_le)

    def _webhook(self, evenement, uid="reserv-1", numero=None, debut=None, secret=SECRET, **extra):
        debut = debut or (timezone.now() + timedelta(days=3)).replace(microsecond=0)
        corps = json.dumps({"triggerEvent": evenement, "payload": {
            "uid": uid, "startTime": debut.isoformat(), "endTime": (debut + timedelta(hours=2)).isoformat(),
            "attendees": [{"email": "jean@exemple.fr", "name": "Jean Martin"}],
            "metadata": {"bon_commande": numero if numero is not None else self.bc.numero},
            "location": "3 rue du Lac, Valence", **extra}}).encode()
        signature = hmac.new(secret.encode(), corps, hashlib.sha256).hexdigest()
        return self.client.post("/commandes/caldiy/webhook/", corps, content_type="application/json",
                                headers={"X-Cal-Signature-256": signature})

    def test_webhook_signature_obligatoire(self):
        self.client.logout()
        self.assertEqual(self._webhook("BOOKING_CREATED", secret="mauvais").status_code, 403)
        self.assertFalse(RendezVous.objects.exists())

    def test_webhook_reservation_puis_annulation(self):
        self.client.logout()
        r = self._webhook("BOOKING_CREATED")
        self.assertEqual(r.json()["bon_commande"], self.bc.numero)
        rdv = RendezVous.objects.get()
        self.assertEqual((rdv.source, rdv.statut), ("caldiy", "confirme"))
        self.bc.refresh_from_db()
        self.assertEqual(self.bc.statut, "en_cours")
        self.assertFalse(self.bc.besoin_rdv)
        self.assertFalse(self.bc.relances_rdv().exists())
        self.assertTrue(Activite.objects.filter(objet__startswith="Intervention Garage des Alpes").exists())
        # rejouée : pas de doublon
        self._webhook("BOOKING_CREATED")
        self.assertEqual(RendezVous.objects.count(), 1)
        self._webhook("BOOKING_CANCELLED")
        rdv.refresh_from_db()
        self.assertEqual(rdv.statut, "annule")
        self.assertTrue(self.bc.besoin_rdv)
        self.assertTrue(self.bc.relances_rdv().filter(objet__startswith="Reprendre").exists())

    def test_webhook_deplacement(self):
        self.client.logout()
        self._webhook("BOOKING_CREATED", uid="a")
        self._webhook("BOOKING_RESCHEDULED", uid="b", rescheduleUid="a")
        self.assertEqual(dict(RendezVous.objects.values_list("uid", "statut")), {"a": "annule", "b": "confirme"})

    def test_webhook_retrouve_le_bc_par_email(self):
        self.client.logout()
        r = self._webhook("BOOKING_CREATED", numero="")
        self.assertEqual(r.json()["bon_commande"], self.bc.numero)

    def test_planifier_sans_agenda(self):
        debut = timezone.localtime(timezone.now() + timedelta(days=2)).replace(hour=14, minute=0, second=0, microsecond=0)
        r = self.client.post(f"/commandes/{self.bc.pk}/rdv/planifier/", {
            "debut": debut.strftime("%Y-%m-%dT%H:%M"), "duree": 90, "lieu": "3 rue du Lac, 26000 Valence"})
        self.assertRedirects(r, f"/commandes/{self.bc.pk}/", fetch_redirect_response=False)
        rdv = RendezVous.objects.get()
        self.assertEqual(rdv.fin - rdv.debut, timedelta(minutes=90))
        self.assertFalse(rdv.agenda_ok)
        page = self.client.get(f"/commandes/{self.bc.pk}/")
        self.assertContains(page, "Rendez-vous pris")

    @override_settings(NEXTCLOUD_URL="https://cloud.exemple.fr", NEXTCLOUD_UTILISATEUR="zapram-psa",
                       NEXTCLOUD_MOT_DE_PASSE="x", NEXTCLOUD_AGENDA="personal_shared_by_camille")
    def test_planifier_ecrit_dans_nextcloud(self):
        with mock.patch("commandes.agenda.urlopen") as ouvrir:
            debut = timezone.localtime(timezone.now() + timedelta(days=2)).replace(hour=9, minute=0)
            self.client.post(f"/commandes/{self.bc.pk}/rdv/planifier/", {
                "debut": debut.strftime("%Y-%m-%dT%H:%M"), "duree": 120, "lieu": "Valence"})
        req = ouvrir.call_args[0][0]
        self.assertEqual(req.get_method(), "PUT")
        self.assertIn("/remote.php/dav/calendars/zapram-psa/personal_shared_by_camille/psa-", req.full_url)
        ics = req.data.decode()
        self.assertIn("BEGIN:VEVENT", ics)
        self.assertIn(f"SUMMARY:Intervention Garage des Alpes · {self.bc.numero}", ics)
        self.assertTrue(all(len(l.encode()) <= 75 for l in ics.split("\r\n")))
        self.assertTrue(RendezVous.objects.get().agenda_ok)


class EcransTests(TestCase):
    def setUp(self):
        self.client.force_login(User.objects.create_superuser("camille", "camille@exemple.fr", "x"))
        Article.objects.create(libelle="Switch UniFi 24 ports", type="produit")
        self.p = devis(lignes=LIGNES)
        self.p.marquer(Proposition.Statut.ACCEPTEE)
        self.bc = BonCommande.objects.get()

    def test_liste_fiche_et_liens(self):
        self.assertContains(self.client.get("/commandes/"), self.bc.numero)
        self.assertContains(self.client.get("/commandes/?filtre=rdv"), self.bc.numero)
        self.assertContains(self.client.get("/commandes/?filtre=commander"), self.bc.numero)
        fiche = self.client.get(f"/commandes/{self.bc.pk}/")
        self.assertContains(fiche, "Rendez-vous à prendre")
        self.assertContains(fiche, "1 à commander")
        self.assertContains(self.client.get(f"/propositions/{self.p.pk}/"), f"bon de commande {self.bc.numero}")
        self.assertContains(self.client.get(f"/affaires/{self.p.opportunite.pk}/"), self.bc.numero)
        self.assertContains(self.client.get("/"), "Bons de commande")

    def test_modifier_noter_une_commande_fournisseur(self):
        url = f"/commandes/{self.bc.pk}/modifier/"
        page = self.client.get(url)
        formset = page.context["lignes"]
        donnees = {"objet": "Refonte", "contact": "", "responsable": "", "notes": "",
                   "lignes-TOTAL_FORMS": str(len(formset.forms)), "lignes-INITIAL_FORMS": str(formset.initial_form_count()),
                   "lignes-MIN_NUM_FORMS": "0", "lignes-MAX_NUM_FORMS": "1000"}
        for i, f in enumerate(formset.forms):
            for nom in f.fields:
                valeur = f[nom].value()
                if isinstance(valeur, bool):
                    if valeur:
                        donnees[f"lignes-{i}-{nom}"] = "on"
                    continue
                donnees[f"lignes-{i}-{nom}"] = "" if valeur is None else valeur
            if f.instance.pk and f.instance.type == "produit":
                donnees[f"lignes-{i}-commande_fournisseur"] = "TD-12345"
        r = self.client.post(url, donnees)
        self.assertRedirects(r, f"/commandes/{self.bc.pk}/", fetch_redirect_response=False)
        switch = self.bc.lignes.get(type="produit")
        self.assertEqual((switch.approvisionnement, switch.commande_fournisseur), ("commande", "TD-12345"))
        self.assertEqual(switch.commande_le, timezone.localdate())
        self.bc.refresh_from_db()
        self.assertEqual(self.bc.statut, "en_cours")
        self.assertEqual(self.bc.lignes_a_commander, [])

    def test_statuts(self):
        url = f"/commandes/{self.bc.pk}/statut/"
        self.client.post(url, {"action": "confirmer"})
        self.bc.refresh_from_db()
        self.assertEqual(self.bc.statut, "confirme")
        self.client.post(url, {"action": "annuler"})
        self.bc.refresh_from_db()
        self.assertEqual(self.bc.statut, "annule")
        self.assertFalse(self.bc.relances_rdv().exists())
        self.client.post(url, {"action": "rouvrir"})
        self.bc.refresh_from_db()
        self.assertEqual(self.bc.statut, "confirme")

    def test_creer_depuis_un_ancien_devis_accepte(self):
        self.bc.lignes.all().delete()
        RendezVous.objects.all().delete()
        self.bc.delete()
        page = self.client.get(f"/propositions/{self.p.pk}/")
        self.assertContains(page, "Créer le bon de commande")
        r = self.client.post(f"/commandes/depuis-devis/{self.p.pk}/")
        self.assertEqual(BonCommande.objects.count(), 1)
        self.assertRedirects(r, f"/commandes/{BonCommande.objects.get().pk}/")


class DroitsTests(TestCase):
    def test_groupe_it_ouvre_les_bons_de_commande_sans_le_commercial(self):
        from droits.models import GroupeAuthentik
        technicien = User.objects.create_user("ak-tech", password="x", is_staff=True)
        GroupeAuthentik.objects.get_or_create(nom="IT")[0].membres.add(technicien)
        p = devis(lignes=LIGNES)
        p.marquer(Proposition.Statut.ACCEPTEE)
        bc = BonCommande.objects.get()
        self.client.force_login(technicien)
        self.assertEqual(self.client.get("/pipeline/").status_code, 403)
        page = self.client.get(f"/commandes/{bc.pk}/")
        self.assertEqual(page.status_code, 200)
        self.assertNotContains(page, f'href="/propositions/{p.pk}/"')
        self.assertContains(self.client.get("/commandes/"), "Bons de commande")
