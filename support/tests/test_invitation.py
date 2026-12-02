import re
from unittest import mock

from django.core import mail
from django.test import TestCase, override_settings
from django.urls import reverse

from clients.models import Contact
from support import authentik
from support.models import InvitationPortail

from .outils import donnees


class FauxAuthentik:
    """Rejoue l'API d'Authentik : comptes, groupes (portail et clients), lien de récupération."""

    def __init__(self, comptes=()):
        self.comptes = list(comptes)
        self.groupes = {"g1": {"pk": "g1", "name": "Support - clients", "users": [], "attributes": {}}}
        self.appels = []

    @property
    def membres(self):
        return self.groupes["g1"]["users"]

    def groupe(self, nom):
        return next((g for g in self.groupes.values() if g["name"] == nom), None)

    def __call__(self, methode, chemin, corps=None, **parametres):
        self.appels.append((methode, chemin))
        if (methode, chemin) == ("GET", "/core/users/"):
            return {"results": [c for c in self.comptes if c["email"] == parametres["email"]]}
        if methode == "GET" and re.fullmatch(r"/core/users/\d+/", chemin):
            return next(c for c in self.comptes if c["pk"] == int(chemin.split("/")[3]))
        if (methode, chemin) == ("POST", "/core/users/"):
            compte = {"pk": 40 + len(self.comptes), **corps}
            self.comptes.append(compte)
            return compte
        if (methode, chemin) == ("GET", "/core/groups/"):
            return {"results": [dict(g) for g in self.groupes.values() if g["name"] == parametres["name"]]}
        if (methode, chemin) == ("POST", "/core/groups/"):
            pk = f"g{len(self.groupes) + 1}"
            self.groupes[pk] = {"pk": pk, "users": [], **corps}
            return dict(self.groupes[pk])
        if chemin.startswith("/core/groups/") and chemin.endswith("/add_user/"):
            self.groupes[chemin.split("/")[3]]["users"].append(corps["pk"])
            return {}
        if methode == "PATCH" and chemin.startswith("/core/groups/"):
            self.groupes[chemin.split("/")[3]].update(corps)
            return dict(self.groupes[chemin.split("/")[3]])
        if chemin.endswith("/recovery/"):
            return {"link": "https://idp.exemple.fr/if/flow/recuperation/?flow_token=abc"}
        raise AssertionError(chemin)


@override_settings(SUPPORT_AUTHENTIK_JETON="jeton", STORAGES={
    "default": {"BACKEND": "django.core.files.storage.InMemoryStorage"},
    "staticfiles": {"BACKEND": "django.contrib.staticfiles.storage.StaticFilesStorage"}})
class InvitationTests(TestCase):
    def setUp(self):
        self.camille, self.pro, _, self.sophie, _ = donnees()
        self.camille.is_superuser = True
        self.camille.save()
        self.client.force_login(self.camille)

    def inviter(self, faux, contact=None):
        with mock.patch.object(authentik, "_appel", faux):
            return self.client.post(reverse("contact_inviter", args=[(contact or self.sophie).pk]),
                                    {"suivant": f"/clients/{self.pro.pk}/"}, follow=True)

    def test_invitation_cree_le_compte_et_envoie_le_lien(self):
        faux = FauxAuthentik()
        self.inviter(faux)
        compte = faux.comptes[0]
        self.assertEqual((compte["email"], compte["type"], compte["username"]),
                         ("sophie@duval.fr", "external", "sophie@duval.fr"))
        self.assertEqual(faux.membres, [compte["pk"]])
        self.assertEqual(mail.outbox[0].to, ["sophie@duval.fr"])
        self.assertIn("flow_token=abc", mail.outbox[0].body)
        self.assertEqual(InvitationPortail.objects.get().contact, self.sophie)
        # Rangé aussi dans le groupe de son client, nommé par le code client.
        groupe = faux.groupe(f"Client - {self.pro.code_client}")
        self.assertEqual(groupe["users"], [compte["pk"]])
        self.assertEqual(groupe["attributes"]["zapram_psa"]["code_client"], self.pro.code_client)

    def test_groupe_client_refuse_n_empeche_pas_l_invitation(self):
        faux = FauxAuthentik()

        def sans_droit_sur_les_groupes(methode, chemin, corps=None, **p):
            if methode == "POST" and chemin == "/core/groups/":
                raise authentik.ErreurAuthentik("Authentik refuse le jeton du CRM.")
            return faux(methode, chemin, corps, **p)
        with mock.patch.object(authentik, "_appel", sans_droit_sur_les_groupes):
            self.client.post(reverse("contact_inviter", args=[self.sophie.pk]), {"suivant": "/"})
        self.assertEqual(len(mail.outbox), 1)
        self.assertEqual(InvitationPortail.objects.count(), 1)

    def test_renvoi_ne_recree_pas_le_compte(self):
        faux = FauxAuthentik()
        self.inviter(faux)
        self.inviter(faux)
        self.assertEqual(len(faux.comptes), 1)
        self.assertEqual(faux.membres, [faux.comptes[0]["pk"]])
        self.assertEqual(len(mail.outbox), 2)
        self.assertEqual(InvitationPortail.objects.count(), 1)

    def test_compte_interne_jamais_invite(self):
        faux = FauxAuthentik([{"pk": 7, "email": "sophie@duval.fr", "type": "internal"}])
        reponse = self.inviter(faux)
        self.assertContains(reponse, "compte interne")
        self.assertEqual(mail.outbox, [])
        self.assertFalse(any(c.endswith("/recovery/") for _, c in faux.appels))

    def test_adresse_en_double_refusee(self):
        Contact.objects.create(nom="Duval", prenom="Marc", email="Sophie@duval.fr")
        faux = FauxAuthentik()
        reponse = self.inviter(faux)
        self.assertContains(reponse, "Plusieurs contacts")
        self.assertEqual(faux.appels, [])

    @override_settings(SUPPORT_AUTHENTIK_JETON="")
    def test_sans_jeton_rien_ne_part(self):
        reponse = self.client.post(reverse("contact_inviter", args=[self.sophie.pk]), follow=True)
        self.assertContains(reponse, "jeton")
        self.assertEqual(mail.outbox, [])

    def test_bouton_dans_l_onglet_contacts_de_la_fiche(self):
        reponse = self.client.get(f"/clients/{self.pro.pk}/contacts/")
        self.assertContains(reponse, reverse("contact_inviter", args=[self.sophie.pk]))

    def test_reserve_a_l_equipe(self):
        self.client.logout()
        reponse = self.client.post(reverse("contact_inviter", args=[self.sophie.pk]))
        self.assertEqual(reponse.status_code, 302)
        self.assertEqual(InvitationPortail.objects.count(), 0)
