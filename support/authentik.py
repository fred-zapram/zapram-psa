"""Invitation d'un contact au portail : compte externe dans Authentik, groupe, lien de mot de passe.

Le CRM parle à l'API d'Authentik avec le jeton d'un compte de service (SUPPORT_AUTHENTIK_JETON).
Il ne connaît jamais le mot de passe du client : Authentik fournit un lien à usage unique
sur lequel le client choisit le sien.
"""
import json
import logging
import urllib.error
import urllib.parse
import urllib.request

from django.conf import settings
from django.utils.translation import gettext as _

log = logging.getLogger(__name__)


class ErreurAuthentik(Exception):
    """Message lisible par l'équipe : affiché tel quel dans le CRM."""


def configure():
    return bool(settings.SUPPORT_AUTHENTIK_JETON)


def _appel(methode, chemin, corps=None, **parametres):
    url = settings.SUPPORT_AUTHENTIK_API.rstrip("/") + chemin
    if parametres:
        url += "?" + urllib.parse.urlencode(parametres)
    requete = urllib.request.Request(
        url, method=methode, data=json.dumps(corps).encode() if corps is not None else None,
        headers={"Authorization": f"Bearer {settings.SUPPORT_AUTHENTIK_JETON}",
                 "Content-Type": "application/json", "Accept": "application/json"})
    try:
        with urllib.request.urlopen(requete, timeout=15) as reponse:
            brut = reponse.read()
    except urllib.error.HTTPError as e:
        detail = e.read().decode(errors="replace")[:300]
        if e.code in (401, 403):
            raise ErreurAuthentik(_("Authentik refuse le jeton du CRM (droits insuffisants ou jeton expiré).")) from e
        raise ErreurAuthentik((_("Authentik a répondu %(code)s : %(detail)s") % {"code": e.code, "detail": detail})) from e
    except (urllib.error.URLError, TimeoutError) as e:
        raise ErreurAuthentik(_("Authentik ne répond pas. Réessayez dans un instant.")) from e
    return json.loads(brut) if brut else {}


def _compte(email):
    trouves = _appel("GET", "/core/users/", email=email).get("results", [])
    return next((u for u in trouves if (u.get("email") or "").lower() == email.lower()), None)


def _groupe():
    nom = settings.SUPPORT_GROUPE_CLIENTS
    trouves = _appel("GET", "/core/groups/", name=nom).get("results", [])
    groupe = next((g for g in trouves if g.get("name") == nom), None)
    if not groupe:
        raise ErreurAuthentik((_("Le groupe « %(nom)s » n'existe pas dans Authentik.") % {"nom": nom}))
    return groupe


def nom_groupe_client(client):
    """Groupe Authentik d'un client, nommé par son code client (jamais par son nom)."""
    return f"{settings.SUPPORT_GROUPE_CLIENT_PREFIXE}{client.code_client}"


def attributs_groupe_client(client):
    """Ce qu'Authentik sait du client : son code et ses domaines mail (rapprochement avec le PSA)."""
    return {"zapram_psa": {"code_client": client.code_client, "client_id": client.pk,
                           "domaines": sorted(client.domaines_mail.values_list("domaine", flat=True))}}


def groupe_client(client, creer=True):
    """Crée ou met à jour le groupe Authentik du client. Renvoie le groupe (dict) ou None.

    Ce groupe ne donne accès à aucune application (aucune liaison) : il range les comptes
    du portail par client. L'accès au portail reste donné par « Support - clients ».
    """
    nom = nom_groupe_client(client)
    trouves = _appel("GET", "/core/groups/", name=nom).get("results", [])
    groupe = next((g for g in trouves if g.get("name") == nom), None)
    attributs = attributs_groupe_client(client)
    if groupe is None:
        if not creer:
            return None
        return _appel("POST", "/core/groups/", {"name": nom, "is_superuser": False, "attributes": attributs})
    actuels = groupe.get("attributes") or {}
    if actuels.get("zapram_psa") != attributs["zapram_psa"]:
        groupe = _appel("PATCH", f"/core/groups/{groupe['pk']}/", {"attributes": {**actuels, **attributs}})
    return groupe


def ranger_dans_groupes_clients(compte_pk, clients):
    """Ajoute le compte au groupe de chacun de ses clients. N'empêche jamais l'invitation :
    si le jeton du PSA n'a pas le droit de gérer les groupes, on le note et on continue."""
    ranges = []
    for client in clients:
        try:
            groupe = groupe_client(client)
            if compte_pk not in (groupe.get("users") or []):
                _appel("POST", f"/core/groups/{groupe['pk']}/add_user/", {"pk": compte_pk})
            ranges.append(groupe["name"])
        except ErreurAuthentik:
            log.warning("Compte Authentik %s non rangé dans le groupe de %s", compte_pk, client.code_client,
                        exc_info=True)
    return ranges


def inviter(contact):
    """Crée (ou retrouve) le compte du contact, l'ajoute au groupe et renvoie (identifiant, lien)."""
    if not configure():
        raise ErreurAuthentik(_("L'invitation n'est pas encore réglée : il manque le jeton Authentik du CRM."))
    email = (contact.email or "").strip()
    if not email:
        raise ErreurAuthentik(_("Ce contact n'a pas d'adresse mail."))
    compte = _compte(email)
    if compte and compte.get("type") not in (None, "external"):
        # Jamais de lien de mot de passe pour un compte de l'équipe ou un compte de service.
        raise ErreurAuthentik(_("Cette adresse est déjà celle d'un compte interne d'Authentik."))
    if not compte:
        compte = _appel("POST", "/core/users/", {
            "username": email, "name": str(contact), "email": email, "is_active": True,
            "type": "external", "path": "clients"})
    groupe = _groupe()
    if compte["pk"] not in groupe.get("users", []):
        _appel("POST", f"/core/groups/{groupe['pk']}/add_user/", {"pk": compte["pk"]})
    ranger_dans_groupes_clients(compte["pk"], contact.clients.all())
    try:
        lien = _appel("POST", f"/core/users/{compte['pk']}/recovery/",
                      {"token_duration": settings.SUPPORT_INVITATION_DUREE}).get("link")
    except ErreurAuthentik as e:
        if " 405 " not in str(e):
            raise
        lien = _appel("GET", f"/core/users/{compte['pk']}/recovery/").get("link")  # anciennes versions
    if not lien:
        raise ErreurAuthentik(_("Authentik n'a pas fourni de lien : vérifiez qu'un parcours de récupération "
                              "est réglé sur la marque."))
    return compte["pk"], lien


def identifiants(pk):
    """Les valeurs possibles du `sub` OpenID de ce compte, selon le réglage du fournisseur
    (identifiant haché par défaut, sinon numéro ou UUID)."""
    compte = _appel("GET", f"/core/users/{int(pk)}/")
    return {str(v) for v in (compte.get("uid"), compte.get("pk"), compte.get("uuid")) if v}
