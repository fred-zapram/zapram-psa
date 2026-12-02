"""Connexion des clients au portail support, par Authentik.

Le portail a son propre fournisseur OpenID dans Authentik (application « Support »,
slug `support`), distinct de celui du CRM : un jeton client ne vaut rien côté CRM.
Les comptes du groupe « Support - clients » entrent ; ils ne sont jamais membres de
l'équipe (is_staff faux) et sont reliés au contact du CRM qui porte la même adresse.
"""
from django.conf import settings
from django.db.models import Q
from mozilla_django_oidc.auth import OIDCAuthenticationBackend
from mozilla_django_oidc.utils import import_from_settings
from mozilla_django_oidc.views import OIDCAuthenticationCallbackView, OIDCAuthenticationRequestView

from clients.models import Contact

CORRESPONDANCE = {
    "OIDC_RP_CLIENT_ID": "SUPPORT_OIDC_RP_CLIENT_ID",
    "OIDC_RP_CLIENT_SECRET": "SUPPORT_OIDC_RP_CLIENT_SECRET",
    "OIDC_OP_AUTHORIZATION_ENDPOINT": "SUPPORT_OIDC_OP_AUTHORIZATION_ENDPOINT",
    "OIDC_OP_TOKEN_ENDPOINT": "SUPPORT_OIDC_OP_TOKEN_ENDPOINT",
    "OIDC_OP_USER_ENDPOINT": "SUPPORT_OIDC_OP_USER_ENDPOINT",
    "OIDC_OP_JWKS_ENDPOINT": "SUPPORT_OIDC_OP_JWKS_ENDPOINT",
}


def reglage_portail(attr, *args):
    return import_from_settings(CORRESPONDANCE.get(attr, attr), *args)


class PortailBackend(OIDCAuthenticationBackend):
    get_settings = staticmethod(reglage_portail)

    def authenticate(self, request, **kwargs):
        if not getattr(request, "portail", False):
            return None
        return super().authenticate(request, **kwargs)

    def verify_claims(self, claims):
        if not super().verify_claims(claims):
            return False
        return settings.SUPPORT_GROUPE_CLIENTS in set(claims.get("groups") or [])

    def filter_users_by_claims(self, claims):
        sub = claims.get("sub")
        if not sub:
            return self.UserModel.objects.none()
        return self.UserModel.objects.filter(username=f"ak-{sub}")

    def create_user(self, claims):
        user = self.UserModel.objects.create_user(username=f"ak-{claims['sub']}")
        return self.update_user(user, claims)

    def update_user(self, user, claims):
        # Les droits d'équipe ne se gèrent que par la connexion au CRM : jamais modifiés ici.
        user.email = claims.get("email", "")
        nom = claims.get("name", "")
        user.first_name, _, user.last_name = nom.partition(" ")
        user.set_unusable_password()
        user.save()
        relier_contact(user)
        return user


def relier_contact(user):
    """Relie le compte au contact du CRM invité au portail, une fois pour toutes.

    Trois verrous, car l'adresse mail seule ne suffit pas à prouver l'identité :
    1. un seul contact porte cette adresse ;
    2. l'équipe a invité ce contact (bouton « Inviter au portail ») ;
    3. le compte Authentik qui se connecte est bien celui créé par l'invitation
       (identifiant `sub` comparé à celui du compte, lu par l'API d'Authentik).
    """
    from . import authentik
    from .models import AccesPortail, InvitationPortail
    if hasattr(user, "acces_portail"):
        return user.acces_portail
    if not user.email:
        return None
    contacts = Contact.objects.filter(Q(email__iexact=user.email))
    if contacts.count() != 1:
        return None
    contact = contacts.get()
    if contact.parti:
        return None  # a quitté l'entreprise (annuaire du client) : pas de nouvel accès
    invitation = InvitationPortail.objects.filter(contact=contact).first()
    if invitation is None:
        return None
    if invitation.compte_authentik and authentik.configure():
        sub = user.username.removeprefix("ak-")
        try:
            if sub not in authentik.identifiants(invitation.compte_authentik):
                return None
        except authentik.ErreurAuthentik:
            return None
    return AccesPortail.objects.create(utilisateur=user, contact=contact, voit_tout_le_client=invitation.manager)


class PortailConnexionView(OIDCAuthenticationRequestView):
    get_settings = staticmethod(reglage_portail)


class PortailRetourView(OIDCAuthenticationCallbackView):
    get_settings = staticmethod(reglage_portail)


def url_deconnexion_portail(request):
    jeton = request.session.get("oidc_id_token", "")
    retour = request.build_absolute_uri("/connexion/")
    return f"{settings.SUPPORT_OIDC_OP_LOGOUT_ENDPOINT}?id_token_hint={jeton}&post_logout_redirect_uri={retour}"
