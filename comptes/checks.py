"""Contrôles de configuration de l'installation (python manage.py check [--deploy]).

En production (DJANGO_DEBUG=0), une erreur ici arrête le démarrage : la commande `migrate`
lancée par l'image exécute ces contrôles avant tout. Les avertissements « --deploy » listent
ce qu'une installation réelle doit encore déclarer.
"""
from django.conf import settings
from django.core.checks import Error, Tags, Warning, register
from django.utils.translation import gettext as _


@register(Tags.compatibility)
def configuration_obligatoire(app_configs, **kwargs):
    erreurs = []
    if not settings.DEBUG and not [h for h in settings.ALLOWED_HOSTS if h not in ("localhost", "127.0.0.1")]:
        erreurs.append(Error(
            _("DJANGO_ALLOWED_HOSTS est vide : déclarer le nom public de l'application (ex. psa.example.com)."),
            id="psa.E001"))
    adresses = (settings.OIDC_OP_AUTHORIZATION_ENDPOINT, settings.OIDC_OP_TOKEN_ENDPOINT,
                settings.OIDC_OP_USER_ENDPOINT, settings.OIDC_OP_JWKS_ENDPOINT)
    if settings.OIDC_ACTIVE and any(a.startswith("/") for a in adresses):
        erreurs.append(Error(
            _("OIDC_RP_CLIENT_ID est déclaré mais pas l'adresse du fournisseur : OIDC_AUTHENTIK_URL "
            "(Authentik) ou les variables OIDC_OP_*_ENDPOINT (autre fournisseur OpenID Connect)."),
            id="psa.E002"))
    if settings.SUPPORT_OIDC_ACTIVE and not settings.SUPPORT_HOTE_PORTAIL:
        erreurs.append(Error(
            _("SUPPORT_OIDC_RP_CLIENT_ID est déclaré mais pas SUPPORT_HOTE_PORTAIL (nom du portail client)."),
            id="psa.E003"))
    return erreurs


@register(Tags.compatibility, deploy=True)
def configuration_recommandee(app_configs, **kwargs):
    manquantes = [nom for nom, valeur in (
        ("PSA_SOCIETE_NOM", settings.PSA_SOCIETE_NOM != "Mon entreprise"),
        ("EMAIL_HOST_USER", settings.EMAIL_HOST_USER),
        ("SUPPORT_EMAIL", settings.SUPPORT_EMAIL),
        ("OIDC_RP_CLIENT_ID", settings.OIDC_ACTIVE),
    ) if not valeur]
    if not manquantes:
        return []
    return [Warning(
        _("Variables d'environnement à déclarer pour une installation réelle : ") + ", ".join(manquantes) + ".",
        hint=_("Voir .env.exemple."), id="psa.W001")]
