from django.contrib.auth.models import User
from django.test import TestCase, override_settings

from comptes.oidc import AuthentikBackend


@override_settings(OIDC_RP_CLIENT_ID="x", OIDC_RP_CLIENT_SECRET="y",
                   OIDC_OP_TOKEN_ENDPOINT="https://idp/t", OIDC_OP_USER_ENDPOINT="https://idp/u",
                   OIDC_OP_JWKS_ENDPOINT="https://idp/j")
class AuthentikTests(TestCase):
    def setUp(self):
        self.b = AuthentikBackend()

    def claims(self, groupes):
        return {"sub": "abc123", "email": "camille@exemple.fr", "name": "Camille Martin", "groups": groupes}

    def test_refus_hors_groupe(self):
        self.assertFalse(self.b.verify_claims(self.claims(["Nextcloud - utilisateurs"])))

    def test_utilisateur(self):
        c = self.claims(["PSA - utilisateurs"])
        self.assertTrue(self.b.verify_claims(c))
        u = self.b.create_user(c)
        self.assertTrue(u.is_staff)
        self.assertFalse(u.is_superuser)
        self.assertTrue(u.groups.filter(name="Équipe CRM").exists())
        self.assertTrue(u.has_perm("clients.change_client"))
        self.assertFalse(u.has_usable_password())

    def test_admin_puis_retrait(self):
        u = self.b.create_user(self.claims(["PSA - administrateurs"]))
        self.assertTrue(u.is_superuser)
        u = self.b.update_user(u, self.claims(["PSA - utilisateurs"]))
        self.assertFalse(User.objects.get(pk=u.pk).is_superuser)

    def test_anciens_noms_crm_acceptes_pendant_le_renommage(self):
        self.assertTrue(self.b.verify_claims(self.claims(["CRM - utilisateurs"])))
        u = self.b.create_user(self.claims(["CRM - administrateurs"]))
        self.assertTrue(u.is_superuser)

    def test_anciens_noms_refuses_une_fois_vides(self):
        from django.conf import settings
        with self.settings(PSA_GROUPES_UTILISATEURS={settings.PSA_GROUPE_UTILISATEURS},
                           PSA_GROUPES_ADMINS={settings.PSA_GROUPE_ADMINS}):
            self.assertFalse(self.b.verify_claims(self.claims(["CRM - utilisateurs"])))

    def test_retrouve_par_sub(self):
        self.b.create_user(self.claims(["PSA - utilisateurs"]))
        self.assertEqual(self.b.filter_users_by_claims(self.claims([])).count(), 1)


class SanteTests(TestCase):
    def test_sante(self):
        r = self.client.get("/sante/")
        self.assertEqual(r.status_code, 200)
        self.assertEqual(r.json(), {"etat": "ok"})


@override_settings(ALLOWED_HOSTS=["app.exemple.fr"])
class SanteHoteTests(TestCase):
    def test_sante_par_127_0_0_1(self):
        r = self.client.get("/sante/", HTTP_HOST="127.0.0.1:8000")
        self.assertEqual(r.status_code, 200)

    def test_autres_pages_refusent_un_hote_inconnu(self):
        r = self.client.get("/admin/login/", HTTP_HOST="127.0.0.1:8000")
        self.assertEqual(r.status_code, 400)


class FournisseurGeneriqueTests(TestCase):
    @override_settings(OIDC_CLAIM_GROUPES="roles")
    def test_claim_des_groupes_reglable(self):
        from comptes.oidc import groupes_de
        self.assertEqual(groupes_de({"roles": ["PSA - utilisateurs"], "groups": ["autre"]}), {"PSA - utilisateurs"})

    @override_settings(OIDC_CLAIM_GROUPES="roles")
    def test_userinfo_complete_par_le_jeton_d_identite(self):
        from unittest import mock

        from mozilla_django_oidc.auth import OIDCAuthenticationBackend

        from comptes.oidc import AuthentikBackend
        jeton = {"sub": "1", "roles": ["PSA - utilisateurs"], "email": "jeton@exemple.fr", "name": "A B"}
        with mock.patch.object(OIDCAuthenticationBackend, "get_userinfo",
                               return_value={"sub": "1", "email": "userinfo@exemple.fr"}):
            infos = AuthentikBackend().get_userinfo("a", "i", jeton)
        # L'userinfo garde la priorité ; ce qui lui manque vient du jeton vérifié.
        self.assertEqual(infos["email"], "userinfo@exemple.fr")
        self.assertEqual(infos["roles"], ["PSA - utilisateurs"])
        self.assertEqual(infos["name"], "A B")
