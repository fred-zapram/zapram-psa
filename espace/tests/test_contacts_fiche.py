from unittest import mock

from django.contrib.auth.models import User
from django.core import mail
from django.test import TestCase, override_settings

from clients.models import Client, Contact
from support import authentik
from support.models import AccesPortail, InvitationPortail
from support.tests.outils import donnees
from support.tests.test_invitation import FauxAuthentik

STOCKAGE = {"default": {"BACKEND": "django.core.files.storage.InMemoryStorage"},
            "staticfiles": {"BACKEND": "django.contrib.staticfiles.storage.StaticFilesStorage"}}


class ContactsClesTests(TestCase):
    """Vue d'ensemble : seuls les contacts clés ; tous les autres sont dans l'onglet Contacts."""

    def setUp(self):
        self.camille = User.objects.create_user("camille", password="x", is_staff=True, is_superuser=True)
        self.client.force_login(self.camille)
        self.c = Client.objects.create(nom="Menuiserie Duval", statut="client")
        self.contacts = []
        for i in range(12):
            p = Contact.objects.create(prenom=f"Prénom{i:02d}", nom=f"Nom{i:02d}", role="Atelier")
            p.clients.add(self.c)
            self.contacts.append(p)

    def test_vue_d_ensemble_sans_etoile_montre_trois_contacts_et_le_lien(self):
        r = self.client.get(f"/clients/{self.c.pk}/")
        self.assertContains(r, "Contacts clés")
        self.assertContains(r, "Prénom02 Nom02")
        self.assertNotContains(r, "Prénom03 Nom03")
        self.assertContains(r, "Tous les contacts (12)")
        self.assertContains(r, "avec l'étoile de l'onglet Contacts")

    def test_manager_du_portail_passe_devant_sans_etoile(self):
        u = User.objects.create_user("m")
        AccesPortail.objects.create(utilisateur=u, contact=self.contacts[9], voit_tout_le_client=True)
        r = self.client.get(f"/clients/{self.c.pk}/")
        self.assertContains(r, "Prénom09 Nom09")

    def test_etoile_choisit_les_contacts_de_la_vue_d_ensemble(self):
        cible = self.contacts[7]
        r = self.client.post(f"/clients/{self.c.pk}/contacts/{cible.pk}/cle/")
        self.assertRedirects(r, f"/clients/{self.c.pk}/contacts/")
        self.assertEqual(list(self.c.contacts_cles.all()), [cible])
        r = self.client.get(f"/clients/{self.c.pk}/")
        self.assertContains(r, "Prénom07 Nom07")
        self.assertNotContains(r, "Prénom00 Nom00")
        self.assertNotContains(r, "avec l'étoile")
        # Second clic : l'étoile est retirée.
        self.client.post(f"/clients/{self.c.pk}/contacts/{cible.pk}/cle/")
        self.assertFalse(self.c.contacts_cles.exists())

    def test_etoile_refusee_pour_le_contact_d_un_autre_client(self):
        autre = Contact.objects.create(nom="Ailleurs")
        r = self.client.post(f"/clients/{self.c.pk}/contacts/{autre.pk}/cle/")
        self.assertEqual(r.status_code, 404)
        self.assertEqual(self.client.get(f"/clients/{self.c.pk}/contacts/{self.contacts[0].pk}/cle/").status_code, 405)

    def test_contacts_contrat_et_facturation(self):
        contrat, factu = self.contacts[5], self.contacts[8]
        self.client.post(f"/clients/{self.c.pk}/contacts/{contrat.pk}/contrat/")
        self.client.post(f"/clients/{self.c.pk}/contacts/{factu.pk}/facturation/")
        self.assertEqual(list(self.c.contacts_contrat.all()), [contrat])
        self.assertEqual(list(self.c.contacts_facturation.all()), [factu])
        # Ils remontent sur la vue d'ensemble, avec leur rôle, à la place du repli.
        r = self.client.get(f"/clients/{self.c.pk}/")
        self.assertContains(r, "Prénom05 Nom05")
        self.assertContains(r, "Prénom08 Nom08")
        self.assertNotContains(r, "Prénom00 Nom00")
        self.assertContains(r, '<span class="etiquette-role">Contrat</span>')
        self.assertContains(r, '<span class="etiquette-role">Facturation</span>')
        onglet = self.client.get(f"/clients/{self.c.pk}/contacts/")
        self.assertContains(onglet, 'data-filtre="facturation">Facturation <span class="n">1</span>')
        self.assertContains(onglet, 'data-roles="contrat "')
        # Second clic : rôle retiré.
        self.client.post(f"/clients/{self.c.pk}/contacts/{contrat.pk}/contrat/")
        self.assertFalse(self.c.contacts_contrat.exists())

    def test_role_inconnu(self):
        r = self.client.post(f"/clients/{self.c.pk}/contacts/{self.contacts[0].pk}/signataire/")
        self.assertEqual(r.status_code, 404)

    def test_onglet_contacts_liste_tout(self):
        r = self.client.get(f"/clients/{self.c.pk}/contacts/")
        self.assertEqual(r.status_code, 200)
        for p in self.contacts:
            self.assertContains(r, str(p))
        self.assertContains(r, 'data-contacts-recherche')
        self.assertContains(r, 'aria-current="true">')

    def test_contacts_de_la_barre_laterale_pas_actif_sur_l_onglet(self):
        r = self.client.get(f"/clients/{self.c.pk}/contacts/")
        self.assertNotContains(r, 'data-libelle="Contacts" aria-current="page"')
        self.assertContains(r, 'data-libelle="Clients" aria-current="page"')


@override_settings(SUPPORT_AUTHENTIK_JETON="jeton", STORAGES=STOCKAGE)
class InvitationGroupeeTests(TestCase):
    def setUp(self):
        self.camille, self.pro, _, self.sophie, _ = donnees()
        self.client.force_login(self.camille)
        self.marc = Contact.objects.create(nom="Duval", prenom="Marc", email="marc@duval.fr")
        self.sans_mail = Contact.objects.create(nom="Sansmail", prenom="Léo")
        self.deja = Contact.objects.create(nom="Deja", prenom="Ana", email="ana@duval.fr")
        for p in (self.marc, self.sans_mail, self.deja):
            p.clients.add(self.pro)
        AccesPortail.objects.create(utilisateur=User.objects.create_user("ana"), contact=self.deja)

    def test_onglet_montre_les_etats_du_portail(self):
        r = self.client.get(f"/clients/{self.pro.pk}/contacts/")
        self.assertContains(r, "Inviter la sélection")
        self.assertContains(r, 'data-etat="utilisateur"')
        self.assertContains(r, "Pas d'adresse mail")
        self.assertContains(r, f'name="contact" value="{self.marc.pk}"')
        self.assertNotContains(r, f'name="contact" value="{self.deja.pk}"')

    def test_inviter_la_selection(self):
        faux = FauxAuthentik()
        ids = [self.sophie.pk, self.marc.pk, self.sans_mail.pk, self.deja.pk]
        with mock.patch.object(authentik, "_appel", faux):
            r = self.client.post(f"/clients/{self.pro.pk}/contacts/inviter/", {"contact": ids}, follow=True)
        self.assertContains(r, "2 invitations au portail envoyées")
        self.assertEqual(sorted(m.to[0] for m in mail.outbox), ["marc@duval.fr", "sophie@duval.fr"])
        self.assertEqual(set(InvitationPortail.objects.values_list("contact", flat=True)), {self.sophie.pk, self.marc.pk})
        self.assertFalse(InvitationPortail.objects.filter(manager=True).exists())

    def test_contact_d_un_autre_client_ignore(self):
        etranger = Contact.objects.create(nom="Autre", email="autre@ailleurs.fr")
        with mock.patch.object(authentik, "_appel", FauxAuthentik()):
            r = self.client.post(f"/clients/{self.pro.pk}/contacts/inviter/", {"contact": [etranger.pk]}, follow=True)
        self.assertContains(r, "Aucun contact à inviter")
        self.assertEqual(mail.outbox, [])

    def test_sans_module_support_refuse(self):
        lea = User.objects.create_user("lea", password="x", is_staff=True)
        self.client.force_login(lea)
        r = self.client.get(f"/clients/{self.pro.pk}/contacts/")
        self.assertNotContains(r, "Inviter la sélection")
        self.assertNotContains(r, "Portail support")
        r = self.client.post(f"/clients/{self.pro.pk}/contacts/inviter/", {"contact": [self.sophie.pk]}, follow=True)
        self.assertContains(r, "pas ouvert pour votre compte")
        self.assertEqual(mail.outbox, [])
