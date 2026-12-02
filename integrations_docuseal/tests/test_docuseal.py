"""Signature des devis par Sign (Docuseal), avec une fausse API Docuseal (aucun appel réseau)."""
import io
import json
import os
import shutil
import tempfile
import urllib.error
import urllib.parse
from datetime import timedelta
from decimal import Decimal
from unittest import mock

from django.contrib.auth.models import User
from django.core.files.storage import default_storage
from django.dispatch import receiver
from django.test import TestCase, override_settings
from django.urls import reverse
from django.utils import timezone
from pypdf import PdfReader

from clients.models import Client, Contact
from commercial.models import Activite, Etape, LigneProposition, Opportunite, Proposition
from commercial.pdf import CHAMP_DATE, CHAMP_NOM, CHAMP_SIGNATURE, pdf_a_signer, pdf_devis
from commercial.signaux import collecter_annexes, devis_signe
from droits.models import GroupeAuthentik
from integrations.execution import lancer, tester
from integrations.models import Integration, JournalSynchro
from integrations.registre import connecteur

from integrations_docuseal import services
from integrations_docuseal.models import Signature

JETON = "jeton-docuseal-de-test"
SECRET = "secret-du-webhook"
ENV = {"INTEGRATION_DOCUSEAL_JETON": JETON, "INTEGRATION_DOCUSEAL_WEBHOOK": SECRET}
SIGN = "https://sign.exemple.fr"


class Reponse(io.BytesIO):
    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False


class FauxDocuseal:
    """Imite les routes de l'API de Docuseal 3.3 utilisées par le connecteur."""

    def __init__(self):
        self.modeles = {}
        self.soumissions = {}
        self.appels = []
        self.suivant = 10

    def importer(self, nom, champs=(CHAMP_SIGNATURE, CHAMP_DATE, CHAMP_NOM)):
        """Ce que fait Docuseal quand on clique « Ouvrir » : un modèle avec les champs du PDF."""
        self.suivant += 1
        types = {CHAMP_SIGNATURE: "signature"}
        self.modeles[self.suivant] = {
            "id": self.suivant, "name": nom, "archived_at": None, "created_at": timezone.now().isoformat(),
            "submitters": [{"name": "Première partie", "uuid": "u1"}],
            "fields": [{"uuid": f"f{i}", "name": n, "type": types.get(n, "text"), "required": False,
                        "submitter_uuid": "u1", "areas": [{"x": .1, "y": .1, "w": .2, "h": .05, "page": 0}]}
                       for i, n in enumerate(champs)]}
        return self.suivant

    def __call__(self, requete, timeout=None):
        url = urllib.parse.urlsplit(requete.full_url)
        corps = json.loads(requete.data) if requete.data else None
        methode = requete.get_method()
        self.appels.append((methode, url.path, dict(urllib.parse.parse_qsl(url.query)), corps,
                            dict(requete.header_items())))
        if url.path.startswith("/fichiers/"):
            return Reponse(b"%PDF-1.7 signe " + url.path.encode())
        return Reponse(json.dumps(self.repondre(methode, url.path[len("/api"):], url.query, corps)).encode())

    def repondre(self, methode, chemin, requete, corps):
        params = dict(urllib.parse.parse_qsl(requete))
        if chemin == "/user":
            return {"email": "commercial@exemple.fr", "first_name": "Camille", "last_name": "Martin"}
        if chemin == "/templates" and methode == "GET":
            return {"data": [m for m in self.modeles.values() if params.get("q", "") in m["name"]]}
        if chemin.startswith("/templates/"):
            modele = self.modeles[int(chemin.split("/")[2])]
            if methode == "PUT":
                modele.update(corps)
            return modele
        if chemin == "/submissions" and methode == "POST":
            self.suivant += 1
            s = corps["submitters"][0]
            self.soumissions[self.suivant] = {
                "id": self.suivant, "status": "pending", "created_at": timezone.now().isoformat(),
                "template": {"id": corps["template_id"], "name": self.modeles[corps["template_id"]]["name"]}, "archived_at": None, "completed_at": None,
                "documents": [], "audit_log_url": None, "combined_document_url": None,
                "submission_events": [],
                "submitters": [{"id": 1, "submission_id": self.suivant, "email": s["email"], "name": s["name"],
                                "opened_at": None, "completed_at": None, "declined_at": None,
                                "values": [{"field": k, "value": v} for k, v in s.get("values", {}).items()]}]}
            return [self.soumissions[self.suivant]["submitters"][0]]
        if chemin == "/submissions" and methode == "GET":
            return {"data": [d for d in self.soumissions.values()
                             if str(d["template"]["id"]) == params.get("template_id")]}
        if chemin.startswith("/submissions/"):
            s = self.soumissions[int(chemin.split("/")[2])]
            if methode == "DELETE":
                s["archived_at"] = timezone.now().isoformat()
            return s
        raise AssertionError(f"route inattendue {methode} {chemin}")

    def envoyer_depuis_sign(self, modele_id, email="sophie@duval.fr", nom="Sophie Duval"):
        """Ce que fait le bouton « Envoyer » de l'écran de Sign, sans passer par le PSA."""
        self.suivant += 1
        self.soumissions[self.suivant] = {
            "id": self.suivant, "status": "pending", "archived_at": None, "completed_at": None,
            "created_at": timezone.now().isoformat(),
            "template": {"id": modele_id, "name": self.modeles[modele_id]["name"]},
            "documents": [], "audit_log_url": None, "combined_document_url": None, "submission_events": [],
            "submitters": [{"id": 1, "submission_id": self.suivant, "email": email, "name": nom,
                            "opened_at": None, "completed_at": None, "declined_at": None, "values": []}]}
        return self.suivant

    def signer(self, soumission_id, nom="Sophie Duval, gérante"):
        s = self.soumissions[soumission_id]
        maintenant = timezone.now().isoformat()
        s.update(status="completed", completed_at=maintenant,
                 combined_document_url=f"{SIGN}/fichiers/devis-signe.pdf",
                 audit_log_url=f"{SIGN}/fichiers/audit.pdf",
                 documents=[{"name": "devis", "url": f"{SIGN}/fichiers/devis-signe.pdf"}])
        s["submitters"][0].update(completed_at=maintenant, opened_at=maintenant,
                                  values=[{"field": CHAMP_NOM, "value": nom}])


@override_settings(INTEGRATIONS_SYNCHRO_EN_FOND=False, NEXTCLOUD_URL="")
class Base(TestCase):
    def setUp(self):
        env = mock.patch.dict(os.environ, ENV)
        env.start()
        self.addCleanup(env.stop)
        self.media = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.media, True)
        media = override_settings(MEDIA_ROOT=self.media)
        media.enable()
        self.addCleanup(media.disable)
        self.faux = FauxDocuseal()
        patch = mock.patch("urllib.request.urlopen", self.faux)
        patch.start()
        self.addCleanup(patch.stop)
        Integration.objects.update_or_create(code="docuseal", defaults={"active": True})
        self.c = connecteur("docuseal")
        self.duval = Client.objects.create(nom="Menuiserie Duval", statut="prospect")
        self.sophie = Contact.objects.create(prenom="Sophie", nom="Duval", role="gérante", email="sophie@duval.fr")
        self.sophie.clients.add(self.duval)
        self.etape = Etape.objects.filter(nature="en_cours").order_by("ordre").first()
        self.affaire = Opportunite.objects.create(client=self.duval, intitule="Postes DAO", etape=self.etape,
                                                  contact=self.sophie)
        self.prop = Proposition.objects.create(opportunite=self.affaire, objet="Deux postes DAO")
        LigneProposition.objects.create(proposition=self.prop, libelle="Station DAO", quantite=2,
                                        prix_unitaire=Decimal("1970"), remise=Decimal("5"))
        LigneProposition.objects.create(proposition=self.prop, libelle="Supervision", quantite=2,
                                        prix_unitaire=Decimal("12"), recurrent=True)

    def preparer_et_importer(self):
        sig = services.preparer(self.prop)
        self.faux.importer(sig.nom_document)
        return sig

    def envoyer(self):
        sig = self.preparer_et_importer()
        return services.envoyer(self.c, sig)


class Pdf(Base):
    def test_pdf_du_devis_a_la_charte(self):
        lecteur = PdfReader(io.BytesIO(pdf_devis(self.prop)))
        texte = "\n".join(p.extract_text() for p in lecteur.pages)
        for attendu in ("Devis", self.prop.numero, "Menuiserie Duval", "Station DAO", "Bon pour accord",
                        "Total TTC"):
            self.assertIn(attendu, texte)
        self.assertFalse(lecteur.get_fields())  # le PDF à imprimer n'a pas de champ de formulaire

    def test_pdf_a_signer_porte_les_champs_reconnus_par_sign(self):
        octets, annexes = pdf_a_signer(self.prop)
        champs = PdfReader(io.BytesIO(octets)).get_fields()
        self.assertEqual(champs[CHAMP_SIGNATURE]["/FT"], "/Sig")
        self.assertEqual(champs[CHAMP_DATE]["/FT"], "/Tx")
        self.assertIn(CHAMP_NOM, champs)
        self.assertEqual(annexes, [])

    def test_annexes_des_autres_modules(self):
        annexe = pdf_devis(self.prop)  # n'importe quel PDF
        pages_devis = pages_annexe = len(PdfReader(io.BytesIO(annexe)).pages)

        @receiver(collecter_annexes)
        def deux_annexes(sender, proposition, **kwargs):
            return [("Schéma réseau.pdf", annexe), ("pas un pdf.txt", b"bonjour")]

        self.addCleanup(collecter_annexes.disconnect, deux_annexes)
        octets, annexes = pdf_a_signer(self.prop)
        self.assertEqual(annexes, ["Schéma réseau.pdf"])
        lecteur = PdfReader(io.BytesIO(octets))
        self.assertEqual(len(lecteur.pages), pages_devis + pages_annexe)
        self.assertEqual(set(lecteur.get_fields()), {CHAMP_SIGNATURE, CHAMP_DATE, CHAMP_NOM})

    def test_totaux_avec_remise_et_tva(self):
        from commercial.pdf import totaux
        t = totaux(self.prop)
        self.assertEqual(t["ponctuel_ht"], Decimal("3743.00"))
        self.assertEqual(t["ponctuel_ttc"], Decimal("4491.60"))
        self.assertEqual(t["mensuel_ttc"], Decimal("28.80"))


class Parcours(Base):
    def test_connecteur_declare(self):
        self.assertEqual(self.c.module, "commercial")
        self.assertEqual(self.c.fichier_coffre(self.c.secrets[0]), "psa-docuseal-jeton.txt")
        self.assertEqual(self.c.fichier_coffre(self.c.secrets[1]), "psa-docuseal-webhook.txt")
        ok, message = tester(self.c)
        self.assertTrue(ok, message)
        self.assertIn("Camille Martin", message)
        self.assertEqual(self.faux.appels[0][4]["X-auth-token"], JETON)

    def test_preparer_puis_pdf_lu_par_sign(self):
        sig = services.preparer(self.prop)
        self.assertEqual((sig.statut, sig.nom_document), (Signature.Statut.A_IMPORTER, f"Devis {self.prop.numero} v1"))
        url = reverse("docuseal_pdf", args=[sig.jeton])
        reponse = self.client.get(url)  # sans connexion, comme Docuseal
        self.assertEqual(reponse.status_code, 200)
        self.assertEqual(reponse["Content-Type"], "application/pdf")
        self.assertTrue(reponse.content.startswith(b"%PDF"))
        self.assertEqual(self.client.get(reverse("docuseal_pdf", args=["mauvais"])).status_code, 404)
        Signature.objects.filter(pk=sig.pk).update(preparee_le=timezone.now() - timedelta(hours=3))
        self.assertEqual(self.client.get(url).status_code, 404)

    def test_envoi(self):
        sig = self.envoyer()
        self.assertEqual(sig.statut, Signature.Statut.ENVOYEE)
        self.assertEqual((sig.signataire_nom, sig.signataire_email), ("Sophie Duval", "sophie@duval.fr"))
        modele = next(iter(self.faux.modeles.values()))
        self.assertEqual(modele["roles"], ["Client"])
        date = next(c for c in modele["fields"] if c["name"] == CHAMP_DATE)
        self.assertEqual((date["type"], date["readonly"], date["default_value"]), ("date", True, "{{date}}"))
        _, chemin, _, corps, _ = [a for a in self.faux.appels if a[0] == "POST"][-1]
        self.assertEqual(chemin, "/api/submissions")
        self.assertEqual(corps["template_id"], modele["id"])
        self.assertEqual(corps["submitters"][0]["email"], "sophie@duval.fr")
        self.assertEqual(corps["submitters"][0]["values"], {CHAMP_NOM: "Sophie Duval, gérante"})
        self.assertIn("{{submitter.link}}", corps["message"]["body"])
        self.assertTrue(corps["expire_at"].startswith(self.prop.validite.isoformat()))
        self.prop.refresh_from_db()
        self.assertEqual(self.prop.statut, Proposition.Statut.ENVOYEE)
        self.assertTrue(Activite.objects.filter(objet__contains=self.prop.numero).exists())  # relance prévue

    def test_envoi_refuse_avant_import(self):
        sig = services.preparer(self.prop)
        with self.assertRaisesMessage(services.ErreurConnecteur, "Sign n'a pas encore le devis"):
            services.envoyer(self.c, sig)

    def test_envoi_refuse_si_devis_modifie_apres_import(self):
        sig = self.preparer_et_importer()
        self.prop.lignes.filter(libelle="Station DAO").update(prix_unitaire=Decimal("1500"))
        with self.assertRaisesMessage(services.ErreurConnecteur, "a changé depuis sa préparation"):
            services.envoyer(self.c, sig)

    def test_preparation_impossible(self):
        self.sophie.email = ""
        self.sophie.save()
        with self.assertRaisesMessage(services.ErreurConnecteur, "Aucune adresse e-mail"):
            services.preparer(self.prop)
        self.prop.marquer(Proposition.Statut.REFUSEE)
        with self.assertRaisesMessage(services.ErreurConnecteur, "ne part plus en signature"):
            services.preparer(self.prop)

    def test_signature_complete_le_cycle(self):
        signaux = []

        @receiver(devis_signe)
        def noter(sender, proposition, signature, **kwargs):
            proposition.refresh_from_db()
            signaux.append((proposition.statut, signature.statut))

        self.addCleanup(devis_signe.disconnect, noter)
        sig = self.envoyer()
        self.faux.signer(sig.soumission_id)
        journal = lancer(self.c, "suivi")
        self.assertEqual(journal.statut, "ok", journal.message)
        sig.refresh_from_db()
        self.prop.refresh_from_db()
        self.affaire.refresh_from_db()
        self.duval.refresh_from_db()
        self.assertEqual(sig.statut, Signature.Statut.SIGNEE)
        self.assertEqual(sig.signataire_nom, "Sophie Duval, gérante")
        self.assertEqual(self.prop.statut, Proposition.Statut.ACCEPTEE)
        self.assertEqual(self.affaire.etape.nature, Etape.Nature.GAGNEE)
        self.assertEqual(self.duval.statut, Client.Statut.CLIENT)
        self.assertEqual(signaux, [(Proposition.Statut.ACCEPTEE, Signature.Statut.SIGNEE)])
        self.assertTrue(sig.chemin_nextcloud.startswith(self.duval.dossier_nextcloud.rstrip("/") + "/Devis/"))
        self.assertIn("signé", sig.chemin_nextcloud)
        with default_storage.open(sig.chemin_nextcloud) as f:
            self.assertTrue(f.read().startswith(b"%PDF-1.7 signe"))
        self.assertTrue(default_storage.exists(sig.chemin_audit))
        # Rejouée : rien ne bouge, pas de second signal.
        lancer(self.c, "suivi")
        self.assertEqual(len(signaux), 1)

    def test_refus_par_le_client(self):
        sig = self.envoyer()
        s = self.faux.soumissions[sig.soumission_id]
        s["status"] = "declined"
        s["submitters"][0]["declined_at"] = timezone.now().isoformat()
        s["submission_events"] = [{"event_type": "decline_form", "data": {"reason": "Trop cher"}}]
        lancer(self.c, "suivi")
        sig.refresh_from_db()
        self.assertEqual((sig.statut, sig.motif_refus), (Signature.Statut.REFUSEE, "Trop cher"))
        self.assertTrue(Activite.objects.filter(objet__startswith="Signature refusée", fait=False).exists())
        self.prop.refresh_from_db()
        self.assertEqual(self.prop.statut, Proposition.Statut.ENVOYEE)  # la négociation peut reprendre

    def test_synchro_repere_l_import_et_l_ouverture(self):
        sig = services.preparer(self.prop)
        lancer(self.c, "suivi")
        sig.refresh_from_db()
        self.assertEqual(sig.statut, Signature.Statut.A_IMPORTER)
        self.faux.importer(sig.nom_document)
        lancer(self.c, "suivi")
        sig.refresh_from_db()
        self.assertEqual(sig.statut, Signature.Statut.PRETE)
        sig = services.envoyer(self.c, sig)
        self.faux.soumissions[sig.soumission_id]["submitters"][0]["opened_at"] = timezone.now().isoformat()
        lancer(self.c, "suivi")
        sig.refresh_from_db()
        self.assertEqual(sig.statut, Signature.Statut.OUVERTE)

    def test_envoi_fait_depuis_sign_repris_par_la_synchro(self):
        sig = self.preparer_et_importer()
        lancer(self.c, "suivi")  # import repéré : « prête à envoyer »
        sig.refresh_from_db()
        self.assertEqual(sig.statut, Signature.Statut.PRETE)
        demande = self.faux.envoyer_depuis_sign(sig.modele_id)
        self.faux.signer(demande)
        journal = lancer(self.c, "suivi")
        self.assertEqual(journal.statut, "ok", journal.message)
        sig.refresh_from_db()
        self.prop.refresh_from_db()
        self.assertEqual((sig.soumission_id, sig.statut), (demande, Signature.Statut.SIGNEE))
        self.assertIsNotNone(sig.envoyee_le)
        self.assertEqual(self.prop.statut, Proposition.Statut.ACCEPTEE)
        self.assertTrue(Activite.objects.filter(objet__contains=self.prop.numero).exists())  # passé par « envoyé »
        self.assertTrue(sig.chemin_nextcloud)

    def test_envoi_depuis_sign_avant_que_la_synchro_voie_l_import(self):
        sig = services.preparer(self.prop)
        modele = self.faux.importer(sig.nom_document)
        self.faux.envoyer_depuis_sign(modele)
        lancer(self.c, "suivi")
        sig.refresh_from_db()
        self.prop.refresh_from_db()
        self.assertEqual(sig.statut, Signature.Statut.ENVOYEE)
        self.assertEqual(self.prop.statut, Proposition.Statut.ENVOYEE)

    def test_synchro_sans_demande_dans_sign_ne_change_rien(self):
        sig = self.preparer_et_importer()
        lancer(self.c, "suivi")
        lancer(self.c, "suivi")
        sig.refresh_from_db()
        self.prop.refresh_from_db()
        self.assertEqual((sig.statut, sig.soumission_id), (Signature.Statut.PRETE, None))
        self.assertEqual(self.prop.statut, Proposition.Statut.BROUILLON)

    def test_annulation(self):
        sig = self.envoyer()
        services.annuler(self.c, sig)
        sig.refresh_from_db()
        self.assertEqual(sig.statut, Signature.Statut.ANNULEE)
        self.assertIsNotNone(self.faux.soumissions[sig.soumission_id]["archived_at"])
        self.assertEqual(services.preparer(self.prop).statut, Signature.Statut.A_IMPORTER)  # on peut recommencer


class Webhook(Base):
    def poster(self, corps, secret=SECRET):
        return self.client.post(reverse("docuseal_webhook"), data=json.dumps(corps), content_type="application/json",
                                HTTP_X_ZAPRAM_SECRET=secret)

    def test_secret_obligatoire(self):
        self.assertEqual(self.poster({"event_type": "form.completed"}, secret="faux").status_code, 401)
        with mock.patch.dict(os.environ, {"INTEGRATION_DOCUSEAL_WEBHOOK": ""}):
            self.assertEqual(self.poster({"event_type": "form.completed"}, secret="").status_code, 401)

    def test_signature_recue(self):
        sig = self.envoyer()
        self.faux.signer(sig.soumission_id)
        reponse = self.poster({"event_type": "form.completed", "data": {"submission_id": sig.soumission_id}})
        self.assertEqual(reponse.status_code, 200)
        sig.refresh_from_db()
        self.assertEqual(sig.statut, Signature.Statut.SIGNEE)
        self.assertTrue(JournalSynchro.objects.filter(origine="evenement", statut="ok").exists())
        # submission.completed qui suit : sans effet.
        self.assertEqual(self.poster({"event_type": "submission.completed",
                                      "data": {"id": sig.soumission_id}}).status_code, 200)

    def test_signature_d_une_demande_envoyee_depuis_sign(self):
        sig = self.preparer_et_importer()
        lancer(self.c, "suivi")
        sig.refresh_from_db()
        demande = self.faux.envoyer_depuis_sign(sig.modele_id)
        self.faux.signer(demande)
        reponse = self.poster({"event_type": "form.completed", "data": {"submission_id": demande}})
        self.assertEqual(reponse.json(), {"ok": True})
        sig.refresh_from_db()
        self.prop.refresh_from_db()
        self.assertEqual((sig.soumission_id, sig.statut), (demande, Signature.Statut.SIGNEE))
        self.assertEqual(self.prop.statut, Proposition.Statut.ACCEPTEE)

    def test_demande_d_un_autre_modele_ignoree(self):
        self.preparer_et_importer()
        autre = self.faux.importer("Contrat sans rapport")
        demande = self.faux.envoyer_depuis_sign(autre)
        reponse = self.poster({"event_type": "form.viewed", "data": {"submission_id": demande}})
        self.assertEqual(reponse.json(), {"ok": True, "ignore": "demande inconnue du PSA"})
        self.assertFalse(JournalSynchro.objects.filter(origine="evenement").exists())

    def test_demande_inconnue_ignoree(self):
        reponse = self.poster({"event_type": "form.viewed", "data": {"submission_id": 999}})
        self.assertEqual(reponse.json(), {"ok": True, "ignore": "demande inconnue du PSA"})

    def test_connecteur_desactive(self):
        Integration.objects.filter(code="docuseal").update(active=False)
        self.assertEqual(self.poster({"event_type": "form.completed"}).status_code, 404)


class Ecrans(Base):
    def setUp(self):
        super().setUp()
        self.camille = User.objects.create_user("camille", password="x", is_staff=True)
        GroupeAuthentik.objects.get_or_create(nom="Sales")[0].membres.add(self.camille)
        self.client.force_login(self.camille)

    def test_page_du_devis_et_parcours(self):
        page = self.client.get(reverse("proposition", args=[self.prop.pk]))
        self.assertContains(page, "Préparer dans Sign")
        self.assertContains(page, f"<h1>Devis {self.prop.numero}")
        reponse = self.client.post(reverse("docuseal_preparer", args=[self.prop.pk]))
        sig = Signature.objects.get(proposition=self.prop)
        self.assertEqual(reponse.status_code, 302)
        self.assertTrue(reponse["Location"].startswith(f"{SIGN}/new?url="))
        cible = urllib.parse.parse_qs(urllib.parse.urlsplit(reponse["Location"]).query)
        self.assertEqual(cible["url"], [f"https://app.exemple.fr/integrations/docuseal/pdf/{sig.jeton}/"])
        self.assertEqual(cible["filename"], [f"Devis {self.prop.numero} v1.pdf"])
        self.assertContains(self.client.get(reverse("proposition", args=[self.prop.pk])), "Envoyer au client")
        self.faux.importer(sig.nom_document)
        reponse = self.client.post(reverse("docuseal_envoyer", args=[self.prop.pk]), follow=True)
        self.assertContains(reponse, "Devis envoyé en signature à Sophie Duval")
        self.assertContains(reponse, "Annuler la demande")
        self.assertContains(self.client.get(reverse("docuseal_signatures")), self.prop.numero)

    def test_pdf_du_devis(self):
        reponse = self.client.get(reverse("proposition_pdf", args=[self.prop.pk]))
        self.assertEqual(reponse["Content-Type"], "application/pdf")

    def test_bloc_absent_si_desactive(self):
        Integration.objects.filter(code="docuseal").update(active=False)
        self.assertNotContains(self.client.get(reverse("proposition", args=[self.prop.pk])), "Préparer dans Sign")
