import shutil
import tempfile
import unittest
import unittest.mock
from decimal import Decimal

from django.contrib.auth.models import User
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase, override_settings
from django.urls import reverse

from annexes import latex, services
from annexes.models import PieceJointeDevis, PropositionCommerciale
from annexes.signaux import annexes_signature
from clients.models import Client
from commercial.models import Etape, LigneProposition, Opportunite, Proposition

PDF = b"%PDF-1.4\n1 0 obj<<>>endobj\ntrailer<<>>\n%%EOF\n"


def _png(largeur=4, hauteur=3):
    """Petit PNG valide (pour la compilation LaTeX)."""
    import struct
    import zlib

    def bloc(genre, donnees):
        return struct.pack(">I", len(donnees)) + genre + donnees + struct.pack(">I", zlib.crc32(genre + donnees))
    lignes = b"".join(b"\x00" + b"\x00\x23\x95" * largeur for _ in range(hauteur))
    return (b"\x89PNG\r\n\x1a\n" + bloc(b"IHDR", struct.pack(">IIBBBBB", largeur, hauteur, 8, 2, 0, 0, 0))
            + bloc(b"IDAT", zlib.compress(lignes)) + bloc(b"IEND", b""))


PNG = _png()

MEDIA = tempfile.mkdtemp(prefix="annexes-tests-")


@override_settings(MEDIA_ROOT=MEDIA, NEXTCLOUD_URL="")
class Base(TestCase):
    @classmethod
    def tearDownClass(cls):
        super().tearDownClass()
        shutil.rmtree(MEDIA, ignore_errors=True)

    def setUp(self):
        self.user = User.objects.create_user("camille", password="x", is_staff=True, is_superuser=True)
        self.client.force_login(self.user)
        self.societe = Client.objects.create(nom="Garage A & B_%", statut="prospect")
        self.affaire = Opportunite.objects.create(client=self.societe, intitule="Réseau Wi-Fi",
                                                  etape=Etape.objects.filter(nature="en_cours").first())
        self.devis = Proposition.objects.create(opportunite=self.affaire, objet="Wi-Fi de l'atelier")
        LigneProposition.objects.create(proposition=self.devis, libelle="Installation", quantite=2,
                                        prix_unitaire=Decimal("450"))
        LigneProposition.objects.create(proposition=self.devis, libelle="Supervision", quantite=1,
                                        prix_unitaire=Decimal("39"), recurrent=True)
        LigneProposition.objects.create(proposition=self.devis, libelle="Bornes", quantite=2,
                                        prix_unitaire=Decimal("200"), remise=Decimal("10"))

    def joindre(self, nom, octets, origine="fichier", lien="", type_mime=None, devis=None):
        f = SimpleUploadedFile(nom, octets, content_type=type_mime or ("application/pdf" if nom.endswith(".pdf") else "image/png"))
        return self.client.post(reverse("annexes_ajouter", args=[(devis or self.devis).pk]),
                                {"origine": origine, "fichiers": [f], "lien": lien})


class PiecesJointesTests(Base):
    def test_ajout_range_le_fichier_dans_le_dossier_du_projet(self):
        r = self.joindre("Plan réseau.pdf", PDF)
        self.assertRedirects(r, reverse("proposition", args=[self.devis.pk]) + "#annexes", fetch_redirect_response=False)
        pj = self.devis.pieces_jointes.get()
        self.assertEqual(pj.fichier.name, f"{self.societe.dossier_nextcloud.rstrip('/')}/Projets/{self.devis.numero}/Plan_réseau.pdf")
        self.assertTrue(pj.joindre_signature)
        self.assertFalse(pj.dans_proposition)
        self.assertEqual(pj.taille, len(PDF))

    def test_image_unifi_va_dans_la_proposition_pas_en_signature(self):
        self.joindre("plan-unifi.png", PNG, origine="unifi", lien="https://design.ui.com/p/abc")
        pj = self.devis.pieces_jointes.get()
        self.assertEqual(pj.origine, "unifi")
        self.assertEqual(pj.lien, "https://design.ui.com/p/abc")
        self.assertTrue(pj.dans_proposition)
        self.assertFalse(pj.joindre_signature)

    def test_lien_seul(self):
        self.client.post(reverse("annexes_ajouter", args=[self.devis.pk]),
                         {"origine": "unifi", "lien": "https://design.ui.com/p/abc"})
        pj = self.devis.pieces_jointes.get()
        self.assertFalse(pj.fichier)
        self.assertFalse(pj.joindre_signature)

    def test_format_refuse(self):
        self.joindre("virus.exe", b"MZ", type_mime="application/octet-stream")
        self.assertFalse(self.devis.pieces_jointes.exists())

    def test_devis_envoye_en_lecture_seule(self):
        self.devis.statut = Proposition.Statut.ENVOYEE
        self.devis.save()
        self.joindre("a.pdf", PDF)
        self.assertFalse(self.devis.pieces_jointes.exists())

    def test_bascules_ordre_et_retrait(self):
        self.joindre("a.pdf", PDF)
        self.joindre("b.pdf", PDF)
        a, b = self.devis.pieces_jointes.all()
        url = reverse("annexes_modifier", args=[b.pk])
        self.client.post(url, {"action": "monter"})
        self.assertEqual([p.nom for p in self.devis.pieces_jointes.all()], ["b.pdf", "a.pdf"])
        self.client.post(url, {"action": "joindre_signature", "valeur": "0"})
        b.refresh_from_db()
        self.assertFalse(b.joindre_signature)
        self.client.post(url, {"action": "dans_proposition", "valeur": "1"})  # un PDF n'est pas une image
        b.refresh_from_db()
        self.assertFalse(b.dans_proposition)
        nom = b.fichier.name
        self.client.post(url, {"action": "supprimer"})
        self.assertFalse(PieceJointeDevis.objects.filter(pk=b.pk).exists())
        self.assertFalse(b.fichier.storage.exists(nom))

    def test_telechargement(self):
        self.joindre("a.pdf", PDF)
        pj = self.devis.pieces_jointes.get()
        r = self.client.get(reverse("annexes_fichier", args=[pj.pk]))
        self.assertEqual(b"".join(r.streaming_content), PDF)

    def test_nouvelle_version_reprend_les_annexes_sans_dupliquer_le_fichier(self):
        self.joindre("a.pdf", PDF)
        PropositionCommerciale.objects.create(devis=self.devis, titre="Wi-Fi", contexte="Texte")
        self.devis.statut = Proposition.Statut.ENVOYEE
        self.devis.save()
        self.client.post(reverse("proposition_version", args=[self.devis.pk]))
        v2 = Proposition.objects.get(opportunite=self.affaire, version=2)
        pj1, pj2 = PieceJointeDevis.objects.order_by("id")
        self.assertEqual(pj2.devis, v2)
        self.assertEqual(pj1.fichier.name, pj2.fichier.name)
        self.assertEqual(v2.proposition_commerciale.contexte, "Texte")
        self.assertIsNone(v2.proposition_commerciale.pdf)
        # Retirer la pièce de la v2 garde le fichier de la v1.
        self.client.post(reverse("annexes_modifier", args=[pj2.pk]), {"action": "supprimer"})
        self.assertTrue(pj1.fichier.storage.exists(pj1.fichier.name))

    def test_la_fiche_du_devis_affiche_les_annexes(self):
        self.joindre("a.pdf", PDF)
        r = self.client.get(reverse("proposition", args=[self.devis.pk]))
        self.assertContains(r, 'id="annexes"')
        self.assertContains(r, "a.pdf")
        self.assertContains(r, "UniFi Design Center")

    def test_reserve_au_module_commercial(self):
        u = User.objects.create_user("tech", password="x", is_staff=True)
        self.client.force_login(u)
        r = self.client.get(reverse("annexes_proposition", args=[self.devis.pk]))
        self.assertEqual(r.status_code, 403)


class SignatureTests(Base):
    def test_annexes_pour_la_signature(self):
        self.joindre("plan.png", PNG, origine="unifi")      # image : jamais envoyée
        self.joindre("b.pdf", PDF)
        self.joindre("c.pdf", PDF)
        c = self.devis.pieces_jointes.get(nom="c.pdf")
        c.joindre_signature = False
        c.save()
        pc = PropositionCommerciale.objects.create(devis=self.devis, titre="Wi-Fi")
        pj = PieceJointeDevis.objects.create(devis=self.devis, origine="proposition", nom="P.pdf",
                                             type_mime="application/pdf", ordre=0)
        pj.fichier.save("P.pdf", SimpleUploadedFile("P.pdf", b"%PDF-prop"))
        pc.pdf = pj
        pc.save()
        self.assertEqual([n for n, _ in annexes_signature(Proposition, proposition=self.devis)], ["P.pdf", "b.pdf"])
        pc.joindre_signature = False
        pc.save()
        self.assertEqual([n for n, _ in services.annexes_pdf(self.devis)], ["b.pdf"])


class PropositionCommercialeTests(Base):
    def test_premiere_ouverture_preremplie(self):
        r = self.client.get(reverse("annexes_proposition", args=[self.devis.pk]))
        self.assertContains(r, "Wi-Fi de l&#x27;atelier")
        self.assertContains(r, "[[activité, effectif, localisation]]")
        self.assertFalse(PropositionCommerciale.objects.exists())

    def test_enregistrer(self):
        r = self.client.post(reverse("annexes_proposition", args=[self.devis.pk]), {
            "titre": "Wi-Fi", "tlp": "amber", "contexte": "Un garage.", "solution": "## Bornes\n\n- U7 Pro",
            "inclure_couts": "on", "joindre_signature": "on", "enregistrer": "1"})
        self.assertRedirects(r, reverse("annexes_proposition", args=[self.devis.pk]))
        pc = self.devis.proposition_commerciale
        self.assertEqual(pc.tlp, "amber")
        self.assertFalse(pc.a_jour)

    def test_tex_echappe_et_reprend_les_couts(self):
        self.joindre("plan.png", PNG, origine="unifi")
        pc = PropositionCommerciale.objects.create(devis=self.devis, titre="Wi-Fi 100 %", tlp="amber",
                                                   contexte="Contexte $x$", support="Contrat **PME-10**")
        source = services.source_tex(pc, finale=True)
        self.assertIn(r"\documentclass[amber,final]{zapram}", source)
        self.assertIn(r"\newcommand{\CustomerName}{Garage A \& B\_\%}", source)
        self.assertIn(r"Wi-Fi 100 \%", source)
        self.assertIn(r"Contexte \$x\$", source)
        self.assertIn(r"Installation & 2 & 450,00~€ & 900,00~€", source)
        self.assertIn(r"Bornes (remise 10~\%) & 2 & 180,00~€ & 360,00~€", source)
        self.assertIn(r"\textbf{Total par an} & & & \textbf{468,00~€}", source)
        self.assertIn(r"\includegraphics", source)
        self.assertIn(r"images/figure-1.png", source)
        self.assertIn(r"\chapter{Contrat de support}", source)
        self.assertIn(self.devis.numero, source)
        r = self.client.get(reverse("annexes_tex", args=[self.devis.pk]))
        self.assertIn("documentclass[amber]{zapram}", r.content.decode())

    def test_sans_compilateur_message_clair(self):
        pc = PropositionCommerciale.objects.create(devis=self.devis, titre="Wi-Fi")
        with unittest.mock.patch("annexes.latex.compilateur", return_value=None):
            r = self.client.post(reverse("annexes_generer", args=[self.devis.pk]), follow=True)
        self.assertContains(r, "XeLaTeX n&#x27;est pas installé")
        pc.refresh_from_db()
        self.assertIsNone(pc.pdf)

    @unittest.skipUnless(latex.compilateur(), "XeLaTeX absent")
    def test_compilation_reelle(self):
        self.joindre("plan.png", PNG, origine="unifi")
        pc = PropositionCommerciale.objects.create(
            devis=self.devis, titre="Wi-Fi de l'atelier", contexte="Le garage [[x]] salariés.",
            si_existant="- 3 PC\n- 1 Mac\n\n| Lieu | Débit |\n|---|---|\n| Atelier | 1 Gb/s |",
            besoins="1. Wi-Fi partout", solution="## Bornes\n\nDes **U7 Pro**.", support="Contrat PME-10.")
        r = self.client.post(reverse("annexes_generer", args=[self.devis.pk]), {"finale": "1"})
        self.assertEqual(r.status_code, 302)
        pc.refresh_from_db()
        self.assertTrue(pc.a_jour)
        self.assertTrue(pc.finale)
        with pc.pdf.fichier.open("rb") as f:
            self.assertTrue(f.read(5).startswith(b"%PDF"))
        self.assertEqual(pc.pdf.nom, f"{self.devis.numero}_-_Proposition_commerciale.pdf")
        # Régénérer remplace le PDF au lieu d'en empiler un second.
        self.client.post(reverse("annexes_generer", args=[self.devis.pk]))
        self.assertEqual(self.devis.pieces_jointes.filter(origine="proposition").count(), 1)


