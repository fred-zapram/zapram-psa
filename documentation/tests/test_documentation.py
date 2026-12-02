from unittest import mock
from urllib.parse import quote

from django.contrib.auth.models import User
from droits.models import GroupeAuthentik
from django.test import TestCase, override_settings

from clients.models import Client, Contact, Site
from documentation import generation, onepassword, rendu
from documentation.models import AccesSecret, Documentation


class RenduTests(TestCase):
    def test_html_echappe_et_marque_les_secrets(self):
        h = rendu.html("Admin : {{secret:nas_admin}} <script>x</script> [[IP ?]] **gras**")
        self.assertIn('data-cle="nas_admin"', h)
        self.assertNotIn("<script>", h)
        self.assertIn('<mark class="a-completer">IP ?</mark>', h)
        self.assertIn("<b>gras</b>", h)

    def test_tex_ne_contient_que_des_references(self):
        t = rendu.tex("| Élément | Valeur |\n|---|---|\n| Admin_1 & co | {{secret:nas_admin}} |\n\n- 100 % [[à voir]]")
        self.assertIn(r"\importpassword{nas_admin}", t)
        self.assertIn(r"Admin\_1 \& co", t)
        self.assertIn(r"100 \% \acompleter{à voir}", t)
        self.assertIn(r"\begin{tabularx}{\textwidth}{X|X}", t)

    def test_etat_et_references(self):
        self.assertEqual(rendu.etat(""), "vide")
        self.assertEqual(rendu.etat("ok [[x]]"), "a_completer")
        self.assertEqual(rendu.etat("ok"), "redigee")
        self.assertEqual(rendu.references("{{secret:a}} {{secret:b}} {{secret:a}}"), ["a", "b"])


class DocumentationTests(TestCase):
    def setUp(self):
        self.camille = User.objects.create_user("camille", password="x", is_staff=True)
        GroupeAuthentik.objects.get_or_create(nom="IT")[0].membres.add(self.camille)  # module Documentation
        self.client.force_login(self.camille)
        self.ferme = Client.objects.create(nom="Ferme des Trois Chênes", statut="client")
        p = Contact.objects.create(nom="Morel", prenom="Julien", role="Gérant", email="j@ferme.example")
        p.clients.add(self.ferme)
        Site.objects.create(client=self.ferme, adresse="12 route de Lyon", code_postal="38460", commune="Crémieu")

    def test_reserve_a_l_equipe(self):
        self.client.logout()
        self.client.force_login(User.objects.create_user("client", password="x"))
        self.assertEqual(self.client.get(f"/documentation/{self.ferme.pk}/").status_code, 302)

    def test_creation_avec_le_plan_type(self):
        r = self.client.get(f"/documentation/{self.ferme.pk}/")
        self.assertEqual(r.status_code, 200)
        doc = self.ferme.documentation
        self.assertEqual(doc.tlp, "red")
        self.assertEqual(doc.sections.count(), 20)
        self.assertEqual(doc.coffre, f"{self.ferme.code_client} - Ferme des Trois Chênes")
        self.assertEqual(doc.volume, f"{self.ferme.code_client}-IDs")
        self.assertContains(r, "Vision globale")

    def test_enregistrer_et_remplir_depuis_la_fiche(self):
        doc = Documentation.pour(self.ferme)
        s = doc.sections.get(cle="serveurs")
        self.client.post(f"/documentation/{self.ferme.pk}/", {"section": s.pk, "contenu": "NAS : {{secret:nas_admin}}"})
        s.refresh_from_db()
        self.assertEqual(s.etat, "redigee")
        self.assertEqual(s.modifie_par, self.camille)
        infos = doc.sections.get(cle="infos")
        self.client.post(f"/documentation/{self.ferme.pk}/", {"section": infos.pk, "action": "fiche"})
        infos.refresh_from_db()
        self.assertIn("Julien Morel", infos.contenu)
        self.assertIn("38460 Crémieu", infos.contenu)

    def test_note_privee_jamais_dans_la_documentation(self):
        self.ferme.categorie, self.ferme.duns, self.ferme.compte_apple = "tpe", "123456789", "1234567"
        self.ferme.notes, self.ferme.note_privee = "Note interne", "Client difficile, paie en retard"
        self.ferme.save()
        doc = Documentation.pour(self.ferme)
        infos = doc.sections.get(cle="infos")
        self.client.post(f"/documentation/{self.ferme.pk}/", {"section": infos.pk, "action": "fiche"})
        infos.refresh_from_db()
        self.assertIn("| Type de client | TPE |", infos.contenu)
        self.assertIn("| D-U-N-S | 123456789 |", infos.contenu)
        self.assertIn("| Compte Apple (SAP) | 1234567 |", infos.contenu)
        tex = generation.tex(doc)
        for texte in (infos.contenu, tex):
            self.assertNotIn("paie en retard", texte)
            self.assertNotIn("Note interne", texte)

    def test_ajouter_un_site(self):
        doc = Documentation.pour(self.ferme)
        self.client.post(f"/documentation/{self.ferme.pk}/site/", {"nom": "Pusignan"})
        cles = list(doc.sections.values_list("cle", flat=True))
        self.assertEqual(len(cles), 23)
        self.assertLess(cles.index("site2-reseau"), cles.index("configs"))
        self.assertGreater(cles.index("site2-reseau"), cles.index("imprimantes"))

    def test_generation_sans_secret(self):
        doc = Documentation.pour(self.ferme)
        doc.tlp = "amber"
        doc.save()
        doc.sections.filter(cle="reseau").update(contenu="Wi-Fi : {{secret:wifi_bureau}}")
        r = self.client.get(f"/documentation/{self.ferme.pk}/generer/", {"fichier": "tex", "finale": "on", "garder_vides": "on"})
        tex = r.content.decode()
        self.assertIn(r"\documentclass[amber,final]{zapram}", tex)
        self.assertIn(r"\renewcommand{\sourcevolumeforpassword}{" + self.ferme.code_client + "-IDs}", tex)
        self.assertIn(r"\importpassword{wifi_bureau}", tex)
        self.assertIn(r"\part{Procédures}", tex)
        script = generation.script_mac(doc)
        self.assertIn(f'OPVAULT="{self.ferme.code_client} - Ferme des Trois Chênes"', script)
        self.assertIn('copier "wifi_bureau" "wifi_bureau"', script)
        self.assertIn(f"{self.ferme.code_client}-IDs.dmg", script)
        r = self.client.get(f"/documentation/{self.ferme.pk}/generer/")
        self.assertContains(r, "REDACTED")

    def test_secrets_sans_connect(self):
        r = self.client.get(f"/documentation/{self.ferme.pk}/secrets/")
        self.assertContains(r, "1Password Connect n'est pas configuré")


@override_settings(ONEPASSWORD_CONNECT_URL="http://connect.test", ONEPASSWORD_CONNECT_JETON="jeton")
class ConnectTests(TestCase):
    def setUp(self):
        self.camille = User.objects.create_user("camille", password="x", is_staff=True)
        GroupeAuthentik.objects.get_or_create(nom="IT")[0].membres.add(self.camille)  # module Documentation
        self.client.force_login(self.camille)
        self.ferme = Client.objects.create(nom="Ferme des Trois Chênes", statut="client")
        self.doc = Documentation.pour(self.ferme)
        self.doc.sections.filter(cle="serveurs").update(contenu="{{secret:nas_admin}} {{secret:absent}}")

    def faux_api(self, chemin):
        if chemin.startswith("/v1/vaults?filter="):
            self.assertIn(quote(f'"{self.ferme.code_client} - Ferme des Trois Chênes"'), chemin)
            return [{"id": "v1"}]
        if chemin == "/v1/vaults/v1/items":
            return [{"id": "i1", "title": "nas_admin", "category": "LOGIN"}]
        if chemin == "/v1/vaults/v1/items/i1":
            return {"fields": [{"purpose": "USERNAME", "value": "zadmin"}, {"purpose": "PASSWORD", "value": "S3cret!"}]}
        raise AssertionError(chemin)

    def test_liste_puis_lecture_journalisee(self):
        with mock.patch.object(onepassword, "_api", side_effect=self.faux_api):
            r = self.client.get(f"/documentation/{self.ferme.pk}/secrets/")
            self.assertContains(r, f"op://{self.ferme.code_client} - Ferme des Trois Chênes/nas_admin/password")
            self.assertContains(r, "absent")
            self.assertNotContains(r, "S3cret!")
            r = self.client.post(f"/documentation/{self.ferme.pk}/secrets/i1/", {"action": "copie"})
        self.assertEqual(r.json(), {"valeur": "S3cret!"})
        self.assertEqual(r["Cache-Control"], "no-store")
        acces = AccesSecret.objects.get()
        self.assertEqual((acces.cle, acces.action, acces.utilisateur), ("nas_admin", "copie", self.camille))

    def test_element_d_un_autre_coffre_refuse(self):
        with mock.patch.object(onepassword, "_api", side_effect=self.faux_api):
            r = self.client.post(f"/documentation/{self.ferme.pk}/secrets/autre/")
        self.assertEqual(r.status_code, 404)
        self.assertFalse(AccesSecret.objects.exists())

    def test_connect_injoignable(self):
        with mock.patch.object(onepassword, "_api", side_effect=onepassword.ErreurConnect("Serveur 1Password Connect injoignable.")):
            r = self.client.get(f"/documentation/{self.ferme.pk}/secrets/")
            self.assertContains(r, "injoignable")
            r = self.client.post(f"/documentation/{self.ferme.pk}/secrets/i1/")
        self.assertEqual(r.status_code, 502)
        self.assertEqual(AccesSecret.objects.get().action, "echec")

    def test_lecture_get_refusee(self):
        self.assertEqual(self.client.get(f"/documentation/{self.ferme.pk}/secrets/i1/").status_code, 405)


class NomCoffreTests(TestCase):
    def test_code_puis_nom(self):
        from documentation.models import nom_coffre
        c = Client.objects.create(nom='Atelier "Bois/Métal"', statut="client")
        self.assertEqual(nom_coffre(c), f"{c.code_client} - Atelier Bois Métal")

    def test_coffre_trouve_par_le_code_si_le_client_est_renomme(self):
        from documentation import onepassword as op

        def api(chemin):
            if chemin.startswith("/v1/vaults?filter="):
                return []
            return [{"id": "a", "name": "CU2701-0009 - AUTRE"}, {"id": "b", "name": "CU2701-0001 - EXEMPLE SARL"}]
        with mock.patch.object(op, "_api", side_effect=api):
            self.assertEqual(op.coffre_id("CU2701-0001 - EXEMPLE"), "b")
            with self.assertRaises(op.ErreurConnect):
                op.coffre_id("CU2701-0002 - DUVAL")


class CleAvecEspacesTests(TestCase):
    def test_titre_1password_avec_espaces(self):
        md = "ABM : {{secret:Exemple - Apple Business Manager}} et {{secret:nas_admin}}"
        self.assertEqual(rendu.references(md), ["Exemple - Apple Business Manager", "nas_admin"])
        self.assertNotIn("{{secret", rendu.html(md))
        tex = rendu.tex(md)
        fichier = rendu.fichier_secret("Exemple - Apple Business Manager")
        self.assertRegex(fichier, r"^Exemple_Apple_Business_Manager-[0-9a-f]{8}$")
        self.assertIn(r"\importpassword{" + fichier + "}", tex)
        self.assertIn(r"\importpassword{nas_admin}", tex)
        self.assertNotEqual(rendu.fichier_secret("a b"), rendu.fichier_secret("a_b"))

    def test_script_mac(self):
        c = Client.objects.create(nom="Exemple", statut="client")
        doc = Documentation.pour(c)
        doc.sections.filter(cle="abm").update(contenu='{{secret:Exemple - Apple "ABM"}}')
        script = generation.script_mac(doc)
        fichier = rendu.fichier_secret('Exemple - Apple "ABM"')
        self.assertIn(f'copier "Exemple - Apple \\"ABM\\"" "{fichier}"', script)
