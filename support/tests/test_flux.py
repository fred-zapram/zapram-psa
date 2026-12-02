import shutil
import tempfile
from datetime import timedelta
from email.message import EmailMessage
from unittest import mock

from django.contrib.auth.models import User
from django.core import mail
from django.test import TestCase, override_settings
from django.utils import timezone

from support import automatismes, courriel, services
from support.models import AccesPortail, Article, InvitationPortail, Message, Ticket
from support.oidc import relier_contact
from support.stockage import NextcloudStorage

from .outils import donnees

MEDIA = tempfile.mkdtemp()


def mail_brut(sujet, texte, de="sophie@duval.fr", **en_tetes):
    m = EmailMessage()
    m["From"], m["To"], m["Subject"] = de, "support@exemple.fr", sujet
    m["Message-ID"] = en_tetes.pop("message_id", f"<{abs(hash(sujet + texte))}@exemple.fr>")
    for k, v in en_tetes.items():
        m[k.replace("_", "-")] = v
    m.set_content(texte)
    return m


@override_settings(MEDIA_ROOT=MEDIA, EMAIL_BACKEND="django.core.mail.backends.locmem.EmailBackend")
class CourrielTests(TestCase):
    @classmethod
    def tearDownClass(cls):
        super().tearDownClass()
        shutil.rmtree(MEDIA, ignore_errors=True)

    def setUp(self):
        self.camille, self.pro, self.part, self.sophie, self.paul = donnees()

    def test_nouveau_mail_cree_un_ticket_et_accuse_reception(self):
        m = mail_brut("Imprimante en panne", "Elle clignote orange.")
        m.add_attachment(b"PNG", maintype="image", subtype="png", filename="photo.png")
        with self.captureOnCommitCallbacks(execute=True):
            msg = courriel.traiter(m.as_bytes())
        t = msg.ticket
        self.assertEqual((t.client, t.demandeur, t.canal), (self.pro, self.sophie, "mail"))
        self.assertEqual(msg.pieces_jointes.get().nom, "photo.png")
        self.assertIn("Espace client/Support/ASK-0001/photo.png", msg.pieces_jointes.get().fichier.name)
        sujets = [e.subject for e in mail.outbox]
        self.assertIn("[ASK-0001] Demande reçue : Imprimante en panne", sujets)
        self.assertTrue(any(s.startswith("Nouveau ticket ASK-0001") for s in sujets))

    def test_reponse_rattachee_par_reference_sans_citation_et_rouvre(self):
        t = services.creer_ticket(sujet="Wi-Fi", client=self.pro, demandeur=self.sophie, canal="mail",
                                  notifier=False)
        t.statut = Ticket.Statut.ATTENTE_CLIENT
        t.save()
        texte = "C'est bon merci\n\nLe lun. 4 janv. 2027, Support Exemple a écrit :\n> ancien message"
        courriel.traiter(mail_brut(f"RE: [{t.reference}] Wi-Fi", texte).as_bytes())
        t.refresh_from_db()
        self.assertEqual(t.statut, Ticket.Statut.OUVERT)
        self.assertEqual(t.messages.last().texte, "C'est bon merci")

    def test_ancien_prefixe_zap_toujours_rattache(self):
        t = services.creer_ticket(sujet="Wi-Fi", client=self.pro, demandeur=self.sophie, canal="mail",
                                  notifier=False)
        self.assertTrue(t.reference.startswith("ASK-"))
        courriel.traiter(mail_brut(f"RE: [ZAP-{t.numero:04d}] Wi-Fi", "Toujours en panne").as_bytes())
        self.assertEqual(Ticket.objects.count(), 1)
        self.assertEqual(t.messages.last().texte, "Toujours en panne")
        self.assertEqual(t.messages.last().ticket.sujet, "Wi-Fi")

    def test_rattachement_par_in_reply_to(self):
        t = services.creer_ticket(sujet="Wi-Fi", client=self.pro, canal="mail", notifier=False,
                                  message_id="<origine@exemple.fr>")
        courriel.traiter(mail_brut("Re: Wi-Fi", "suite", In_Reply_To="<origine@exemple.fr>").as_bytes())
        self.assertEqual(t.messages.count(), 2)

    def test_inconnu_a_qualifier_et_doublons_et_robots_ignores(self):
        brut = mail_brut("Bonjour", "Je cherche un informaticien", de="Inconnu <x@y.fr>").as_bytes()
        courriel.traiter(brut)
        self.assertIsNone(courriel.traiter(brut))  # même Message-ID
        t = Ticket.objects.get()
        self.assertIsNone(t.client)
        self.assertEqual(t.demandeur_email, "x@y.fr")
        self.assertIsNone(courriel.traiter(mail_brut("Absent", "Je suis absent", Auto_Submitted="auto-replied").as_bytes()))
        self.assertEqual(Ticket.objects.count(), 1)

    def test_message_sur_ticket_ferme_ouvre_un_ticket_lie(self):
        t = services.creer_ticket(sujet="Wi-Fi", client=self.pro, demandeur=self.sophie, notifier=False)
        t.statut = Ticket.Statut.FERME
        t.save()
        m = courriel.traiter(mail_brut(f"[{t.reference}] Wi-Fi", "Ça recommence").as_bytes())
        self.assertNotEqual(m.ticket, t)
        self.assertIn(t, m.ticket.lie_a.all())
        self.assertEqual(m.ticket.messages.count(), 1)

    def test_reponse_de_l_equipe_envoyee_et_premiere_reponse(self):
        t = services.creer_ticket(sujet="Wi-Fi", client=self.pro, demandeur=self.sophie, notifier=False)
        with self.captureOnCommitCallbacks(execute=True):
            services.repondre(t, texte="Redémarrez la box.", auteur=self.camille, temps_min=10)
        t.refresh_from_db()
        self.assertEqual(t.statut, Ticket.Statut.OUVERT)
        self.assertIsNotNone(t.premiere_reponse_le)
        self.assertEqual(t.assigne, self.camille)
        self.assertEqual(t.saisies_temps.get().duree_facturee_min, 15)
        self.assertEqual(mail.outbox[-1].to, ["sophie@duval.fr"])
        self.assertTrue(t.messages.filter(type="reponse").exclude(message_id="").exists())
        with self.captureOnCommitCallbacks(execute=True):
            services.repondre(t, texte="Note perso", auteur=self.camille, interne=True)
        self.assertEqual(len(mail.outbox), 1)

    def test_fusion(self):
        a = services.creer_ticket(sujet="Wi-Fi", client=self.pro, notifier=False)
        b = services.creer_ticket(sujet="Wi-Fi encore", client=self.pro, notifier=False)
        services.fusionner(a, [b], self.camille)
        b.refresh_from_db()
        self.assertEqual((b.statut, b.fusionne_dans), (Ticket.Statut.FERME, a))
        self.assertEqual(a.messages.filter(type="client").count() + a.messages.filter(type="note").count(), 2)
        m = courriel.traiter(mail_brut(f"[{b.reference}] suite", "et alors ?").as_bytes())
        self.assertEqual(m.ticket, a)


@override_settings(EMAIL_BACKEND="django.core.mail.backends.locmem.EmailBackend", SUPPORT_RELANCE_JOURS=3,
                   SUPPORT_RESOLUTION_SANS_REPONSE_JOURS=7, SUPPORT_FERMETURE_JOURS=5)
class AutomatismesTests(TestCase):
    def test_relance_resolution_fermeture_et_alerte(self):
        camille, pro, part, sophie, paul = donnees()
        t = services.creer_ticket(sujet="x", client=pro, demandeur=sophie, notifier=False)
        t.statut = Ticket.Statut.ATTENTE_CLIENT
        t.save()
        maintenant = timezone.now()
        self.assertEqual(automatismes.relancer_clients(maintenant + timedelta(days=2)), 0)
        self.assertEqual(automatismes.relancer_clients(maintenant + timedelta(days=4)), 1)
        self.assertIn("Avez-vous pu avancer", mail.outbox[-1].subject)
        self.assertEqual(automatismes.relancer_clients(maintenant + timedelta(days=5)), 0)
        automatismes.relancer_clients(maintenant + timedelta(days=12))
        t.refresh_from_db()
        self.assertEqual(t.statut, Ticket.Statut.RESOLU)
        Ticket.objects.filter(pk=t.pk).update(resolu_le=maintenant - timedelta(days=6))
        automatismes.fermer_resolus(maintenant)
        t.refresh_from_db()
        self.assertEqual(t.statut, Ticket.Statut.FERME)
        urgent = services.creer_ticket(sujet="y", client=pro, priorite=4, notifier=False)
        self.assertEqual(automatismes.alerter_sla(urgent.resolution_due), 1)
        self.assertEqual(automatismes.alerter_sla(urgent.resolution_due), 0)


@override_settings(MEDIA_ROOT=MEDIA, ALLOWED_HOSTS=["app.exemple.fr", "support.exemple.fr", "testserver"])
class PortailTests(TestCase):
    hote = {"HTTP_HOST": "support.exemple.fr"}

    def setUp(self):
        self.camille, self.pro, self.part, self.sophie, self.paul = donnees()
        self.u = User.objects.create_user("ak-1", email="Sophie@Duval.fr")
        # Seuls les contacts invités par l'équipe sont reliés à un compte du portail.
        InvitationPortail.objects.create(contact=self.sophie, envoyee_le=timezone.now())
        self.client.force_login(self.u)

    def test_compte_relie_par_adresse_et_demande(self):
        r = self.client.get("/", **self.hote)
        self.assertContains(r, "Bonjour Sophie")
        self.assertEqual(AccesPortail.objects.get().contact, self.sophie)
        r = self.client.post("/demande/", {"sujet": "Plus d'Internet", "urgence": "3", "description": "Box éteinte"},
                             **self.hote)
        t = Ticket.objects.get()
        self.assertRedirects(r, f"/tickets/{t.numero}/", fetch_redirect_response=False)
        self.assertEqual((t.client, t.demandeur, t.canal, t.priorite), (self.pro, self.sophie, "portail", 3))

    def test_cloisonnement_et_notes_internes_cachees(self):
        relier_contact(self.u)
        autre = services.creer_ticket(sujet="Secret Martin", client=self.part, demandeur=self.paul, notifier=False)
        mien = services.creer_ticket(sujet="Le mien", client=self.pro, demandeur=self.sophie, notifier=False)
        services.repondre(mien, texte="Mot de passe admin : 1234", auteur=self.camille, interne=True)
        services.repondre(mien, texte="Bonjour Sophie", auteur=self.camille)
        self.assertEqual(self.client.get(f"/tickets/{autre.numero}/", **self.hote).status_code, 404)
        r = self.client.get(f"/tickets/{mien.numero}/", **self.hote)
        self.assertContains(r, "Bonjour Sophie")
        self.assertNotContains(r, "Mot de passe admin")
        self.assertNotContains(self.client.get("/", **self.hote), "Secret Martin")

    def test_reponse_resolution_et_avis(self):
        relier_contact(self.u)
        t = services.creer_ticket(sujet="Le mien", client=self.pro, demandeur=self.sophie, notifier=False)
        t.statut = Ticket.Statut.ATTENTE_CLIENT
        t.save()
        self.client.post(f"/tickets/{t.numero}/", {"texte": "Voici la capture"}, **self.hote)
        t.refresh_from_db()
        self.assertEqual(t.statut, Ticket.Statut.OUVERT)
        self.client.post(f"/tickets/{t.numero}/resolu/", **self.hote)
        self.client.post(f"/tickets/{t.numero}/avis/", {"note": "3", "commentaire": "Rapide"}, **self.hote)
        t.refresh_from_db()
        self.assertEqual((t.statut, t.satisfaction), (Ticket.Statut.RESOLU, 3))

    def test_portail_sans_admin_et_client_renvoye_depuis_le_crm(self):
        self.assertEqual(self.client.get("/admin/", **self.hote).status_code, 404)
        self.assertEqual(self.client.get("/clients/", **self.hote).status_code, 404)
        relier_contact(self.u)
        r = self.client.get("/clients/", HTTP_HOST="app.exemple.fr")
        self.assertRedirects(r, "https://support.exemple.fr/", fetch_redirect_response=False)

    def test_compte_non_relie(self):
        self.client.force_login(User.objects.create_user("ak-2", email="inconnu@x.fr"))
        self.assertEqual(self.client.get("/", **self.hote).status_code, 403)

    def test_aide_et_suggestions(self):
        relier_contact(self.u)
        Article.objects.create(titre="Redémarrer la box Internet", contenu="Débranchez.", mots_cles="internet, wifi",
                               statut="publie")
        Article.objects.create(titre="Procédure interne", contenu="x", statut="publie", visibilite="interne",
                               mots_cles="internet")
        r = self.client.get("/aide/suggestions/?q=plus d'internet au bureau", **self.hote)
        self.assertEqual([a["titre"] for a in r.json()["articles"]], ["Redémarrer la box Internet"])
        self.assertNotContains(self.client.get("/aide/", **self.hote), "Procédure interne")
        self.assertContains(self.client.get("/aide/redemarrer-la-box-internet/", **self.hote), "Débranchez")


@override_settings(MEDIA_ROOT=MEDIA)
class EcransTests(TestCase):
    def setUp(self):
        self.camille, self.pro, self.part, self.sophie, self.paul = donnees()
        self.client.force_login(self.camille)

    def test_pages(self):
        t = services.creer_ticket(sujet="Wi-Fi", client=self.pro, demandeur=self.sophie, notifier=False)
        Article.objects.create(titre="Guide", contenu="x")
        for url in ["/support/", "/support/?vue=retard&q=ASK-1", "/support/?vue=tous&priorite=2",
                    "/support/nouveau/", f"/support/{t.numero}/", f"/support/{t.numero}/modifier/",
                    "/support/aide/", "/support/aide/nouveau/", "/support/rapports/?jours=90",
                    f"/clients/{self.pro.pk}/", "/"]:
            self.assertEqual(self.client.get(url).status_code, 200, url)

    def test_creation_reponse_proprietes_temps_lien(self):
        r = self.client.post("/support/nouveau/", {
            "client": self.part.pk, "sujet": "Ordinateur lent", "description": "Depuis hier", "canal": "telephone",
            "type": "incident", "priorite": 2, "statut": "nouveau", "assigne": self.camille.pk})
        t = Ticket.objects.get()
        self.assertRedirects(r, f"/support/{t.numero}/")
        self.client.post(f"/support/{t.numero}/", {"texte": "Je regarde", "statut": "ouvert", "mode": "distance",
                                                  "temps_min": "20"})
        self.client.post(f"/support/{t.numero}/proprietes/", {"statut": "resolu", "priorite": 3, "type": "incident"})
        self.client.post(f"/support/{t.numero}/temps/", {"date": "2027-03-01", "mode": "sur_place",
                                                        "duree_reelle_min": 30, "facturable": "on"})
        t.refresh_from_db()
        self.assertEqual((t.statut, t.priorite), ("resolu", 3))
        self.assertEqual(sorted(s.duree_facturee_min for s in t.saisies_temps.all()), [30, 60])
        self.assertTrue(t.messages.filter(type="systeme").exists())
        autre = services.creer_ticket(sujet="Lent encore", client=self.part, notifier=False)
        self.client.post(f"/support/{autre.numero}/lier/", {"reference": t.reference, "action": "fusionner"})
        autre.refresh_from_db()
        self.assertEqual(autre.fusionne_dans, t)

    def test_piece_jointe_reservee_a_l_equipe(self):
        t = services.creer_ticket(sujet="x", client=self.pro, notifier=False,
                                  fichiers=[("note.txt", b"bonjour", "text/plain")])
        pj = Message.objects.get(ticket=t).pieces_jointes.get()
        self.assertEqual(b"".join(self.client.get(f"/support/fichiers/{pj.pk}/").streaming_content), b"bonjour")
        self.client.logout()
        self.assertEqual(self.client.get(f"/support/fichiers/{pj.pk}/").status_code, 302)


class NextcloudTests(TestCase):
    def test_depot_cree_les_dossiers_puis_envoie(self):
        from urllib.error import HTTPError
        appels = []

        def faux_urlopen(req, timeout):
            appels.append((req.get_method(), req.full_url))
            if req.get_method() == "MKCOL" and "CLIENTS" in req.full_url and req.full_url.endswith("CLIENTS"):
                raise HTTPError(req.full_url, 405, "existe", {}, None)
            return mock.MagicMock()

        from django.core.files.base import ContentFile
        s = NextcloudStorage(url="https://cloud.exemple.fr", utilisateur="crm", mot_de_passe="x")
        with mock.patch("support.stockage.urlopen", faux_urlopen):
            s._save("EXEMPLE/CLIENTS/DUVAL/Espace client/Support/ASK-0001/a b.png", ContentFile(b"x"))
        self.assertEqual([m for m, _ in appels], ["MKCOL"] * 6 + ["PUT"])
        self.assertEqual(appels[-1][1], "https://cloud.exemple.fr/remote.php/dav/files/crm/"
                                        "EXEMPLE/CLIENTS/DUVAL/Espace%20client/Support/ASK-0001/a%20b.png")


    @override_settings(NEXTCLOUD_RACINE_COMPTE="CLIENTS")
    def test_dossier_partage_vu_a_la_racine_du_compte(self):
        appels = []

        def faux_urlopen(req, timeout):
            appels.append((req.get_method(), req.full_url))
            return mock.MagicMock()

        from django.core.files.base import ContentFile
        s = NextcloudStorage(url="https://cloud.exemple.fr", utilisateur="zapram-psa", mot_de_passe="x")
        with mock.patch("support.stockage.urlopen", faux_urlopen):
            s._save("EXEMPLE/CLIENTS/CU2701-0001/Espace client/Support/ASK-0001/a.png", ContentFile(b"x"))
        base = "https://cloud.exemple.fr/remote.php/dav/files/zapram-psa/"
        self.assertEqual(appels[0], ("MKCOL", base + "CLIENTS"))
        self.assertEqual(appels[-1], ("PUT", base + "CLIENTS/CU2701-0001/Espace%20client/Support/ASK-0001/a.png"))
        self.assertFalse(any("ZAPRAM" in u for _, u in appels))
