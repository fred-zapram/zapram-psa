from datetime import timedelta

from django.contrib.auth.models import User
from django.core import mail
from django.test import TestCase, override_settings
from django.utils import timezone

from chrono import services as chrono_services
from support import problemes as prb
from support import services
from support.models import Categorie, Probleme, TempsProbleme, Ticket

from .outils import donnees


@override_settings(EMAIL_BACKEND="django.core.mail.backends.locmem.EmailBackend")
class ProblemesTests(TestCase):
    def setUp(self):
        self.camille, self.pro, self.part, self.sophie, self.paul = donnees()
        self.client.force_login(self.camille)
        self.mail = Categorie.objects.get_or_create(nom="Messagerie test")[0]

    def incident(self, sujet, client=None, **champs):
        return services.creer_ticket(sujet=sujet, client=client or self.pro, notifier=False, **champs)

    # --- Repérage -------------------------------------------------------------------------------
    def test_sujets_semblables(self):
        self.assertTrue(prb.se_ressemblent("Imprimante du bureau muette", "L'imprimante n'imprime plus rien"))
        self.assertTrue(prb.se_ressemblent("Mails bloqués dans Outlook", "Outlook : mails bloqués"))
        self.assertFalse(prb.se_ressemblent("Imprimante muette", "Wi-Fi coupé"))
        self.assertFalse(prb.se_ressemblent("Problème urgent", "Panne urgente"))  # mots vides seulement

    def test_trois_incidents_semblables_font_une_repetition(self):
        a = self.incident("Imprimante muette")
        self.incident("L'imprimante n'imprime plus", client=self.part)
        self.assertEqual(prb.repetitions_de(a), [])  # 2 seulement, sous le seuil
        self.incident("Imprimante muette depuis ce matin")
        rep = prb.repetitions_de(a)
        self.assertEqual(len(rep), 1)
        self.assertEqual(len(rep[0].tickets), 3)
        self.assertEqual(rep[0].nb_clients, 2)
        self.assertEqual(len(prb.repetitions()), 1)

    def test_meme_categorie_et_vieux_incidents_ignores(self):
        vieux = self.incident("Messages en attente", categorie=self.mail)
        Ticket.objects.filter(pk=vieux.pk).update(cree_le=timezone.now() - timedelta(days=10))
        a = self.incident("Outlook plante", categorie=self.mail)
        self.incident("Envoi impossible", categorie=self.mail)
        self.assertEqual(prb.repetitions_de(a), [])
        self.incident("Réception lente", categorie=self.mail)
        self.assertEqual(prb.repetitions_de(a)[0].motif, "Même catégorie « Messagerie test »")

    def test_panne_generale_deux_fois_le_meme_jour(self):
        a = self.incident("Plus rien ne marche", etiquettes="panne-generale")
        self.incident("Tout est bloqué", etiquettes="panne-generale", client=self.part)
        self.assertIn("Panne générale", prb.repetitions_de(a)[0].motif)

    def test_demande_de_service_et_ticket_rattache_ne_comptent_pas(self):
        a = self.incident("Imprimante muette", type=Ticket.Type.DEMANDE)
        self.assertEqual(prb.repetitions_de(a), [])
        p = prb.creer(titre="Imprimantes", tickets=[self.incident("Imprimante muette")])
        self.incident("Imprimante muette encore")
        self.incident("Imprimante muette toujours")
        self.assertFalse(any(t.probleme_id for r in prb.repetitions() for t in r.tickets))
        self.assertEqual(p.incidents.count(), 1)

    # --- Écrans ---------------------------------------------------------------------------------
    def test_creer_un_probleme_depuis_une_repetition(self):
        ts = [self.incident(s) for s in ("Imprimante muette", "Imprimante en panne", "Imprimante muette ici")]
        ids = ",".join(str(t.pk) for t in ts)
        page = self.client.get(f"/support/problemes/nouveau/?tickets={ids}")
        self.assertContains(page, "ASK-0001 · Imprimante muette")
        r = self.client.post("/support/problemes/nouveau/", {
            "titre": "Pilote d'impression cassé", "symptome": "", "priorite": 3, "responsable": self.camille.pk,
            "candidats": ids, "tickets": [ts[0].pk, ts[2].pk]})
        p = Probleme.objects.get()
        self.assertRedirects(r, f"/support/problemes/{p.numero}/")
        self.assertEqual(p.reference, "PRB-0001")
        self.assertEqual(set(p.incidents.all()), {ts[0], ts[2]})
        self.assertTrue(ts[0].messages.filter(texte__contains="PRB-0001").exists())

    def test_liste_fiche_et_menu(self):
        ts = [self.incident(s) for s in ("Imprimante muette", "Imprimante en panne", "Imprimante muette ici")]
        liste = self.client.get("/support/problemes/")
        self.assertContains(liste, "Répétitions repérées")
        self.assertContains(liste, "Créer un problème")
        fiche_ticket = self.client.get(f"/support/{ts[0].numero}/")
        self.assertContains(fiche_ticket, "3 incidents semblables")
        p = prb.creer(titre="Imprimantes", tickets=ts, auteur=self.camille)
        self.assertContains(self.client.get(f"/support/problemes/{p.numero}/"), "Incidents rattachés")
        self.assertContains(self.client.get("/support/"), "PRB-0001")

    def test_cause_rend_erreur_connue_et_contournement_sur_le_ticket(self):
        t = self.incident("Mails bloqués")
        p = prb.creer(titre="Relais SMTP", tickets=[t])
        self.client.post(f"/support/problemes/{p.numero}/", {
            "statut": "ouvert", "priorite": 3, "symptome": "", "cause": "Certificat expiré",
            "contournement": "Passer par le webmail"})
        p.refresh_from_db()
        self.assertEqual(p.statut, Probleme.Statut.ERREUR_CONNUE)
        page = self.client.get(f"/support/{t.numero}/")
        self.assertContains(page, "Passer par le webmail")
        self.assertContains(page, "Insérer dans la réponse")

    def test_rattacher_et_detacher_depuis_le_ticket(self):
        t = self.incident("Wi-Fi coupé")
        p = prb.creer(titre="Borne Wi-Fi")
        self.client.post(f"/support/{t.numero}/probleme/", {"probleme": "PRB-0001"})
        t.refresh_from_db()
        self.assertEqual(t.probleme, p)
        self.client.post(f"/support/{t.numero}/probleme/", {"action": "detacher"})
        t.refresh_from_db()
        self.assertIsNone(t.probleme)
        self.client.post(f"/support/problemes/{p.numero}/rattacher/", {"reference": ["ASK-0001"]})
        t.refresh_from_db()
        self.assertEqual(t.probleme, p)

    def test_resoudre_le_probleme_resout_les_incidents_et_previent_les_clients(self):
        a = self.incident("Mails bloqués", demandeur=self.sophie)
        b = self.incident("Mails bloqués aussi", client=self.part, demandeur=self.paul)
        deja = self.incident("Mails bloqués réglé")
        deja.statut = Ticket.Statut.FERME
        deja.save()
        p = prb.creer(titre="Relais SMTP", tickets=[a, b, deja])
        mail.outbox.clear()
        with self.captureOnCommitCallbacks(execute=True):
            r = self.client.post(f"/support/problemes/{p.numero}/resoudre/", {
                "resolution": "Certificat renouvelé", "incidents": "on",
                "message": "Bonjour, c'est réparé."})
        self.assertRedirects(r, f"/support/problemes/{p.numero}/")
        p.refresh_from_db()
        self.assertEqual(p.statut, Probleme.Statut.RESOLU)
        self.assertIsNotNone(p.resolu_le)
        for t in (a, b):
            t.refresh_from_db()
            self.assertEqual(t.statut, Ticket.Statut.RESOLU)
            self.assertTrue(t.messages.filter(type="reponse", texte="Bonjour, c'est réparé.").exists())
        deja.refresh_from_db()
        self.assertEqual(deja.statut, Ticket.Statut.FERME)
        destinataires = {d for m in mail.outbox for d in m.to}
        self.assertTrue({"sophie@duval.fr", "paul@martin.fr"} <= destinataires)

    def test_resoudre_sans_les_incidents(self):
        a = self.incident("Mails bloqués")
        p = prb.creer(titre="Relais SMTP", tickets=[a])
        self.client.post(f"/support/problemes/{p.numero}/resoudre/", {"resolution": "Corrigé", "message": "x"})
        a.refresh_from_db()
        self.assertEqual(a.statut, Ticket.Statut.NOUVEAU)
        self.client.post(f"/support/problemes/{p.numero}/rouvrir/")
        p.refresh_from_db()
        self.assertEqual(p.statut, Probleme.Statut.OUVERT)

    def test_chrono_sur_un_probleme_non_facture(self):
        p = prb.creer(titre="Relais SMTP")
        c = chrono_services.demarrer(self.camille, p)
        saisie = chrono_services.arreter(c, minutes=25)
        self.assertIsInstance(saisie, TempsProbleme)
        self.assertEqual(saisie.duree_min, 25)
        self.assertContains(self.client.get(f"/support/problemes/{p.numero}/"), "25 min")

    def test_reserve_au_module_support(self):
        autre = User.objects.create_user("lea", password="x", is_staff=True)
        self.client.force_login(autre)
        self.assertNotEqual(self.client.get("/support/problemes/").status_code, 200)
