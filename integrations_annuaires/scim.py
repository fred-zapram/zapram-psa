"""Point d'entrée SCIM 2.0 (RFC 7643 / 7644) : l'annuaire du client pousse ses arrivées et départs.

Adresse : <adresse du PSA>/integrations/annuaires/scim/v2/ ; authentification « Bearer » avec le
jeton propre au client (le PSA n'en garde que l'empreinte SHA-256). Seule la ressource User est gérée,
les groupes servent côté client à choisir qui est envoyé. Appelé par Entra ID (provisionnement),
Okta, JumpCloud, Authentik… et par le script Active Directory lancé par Datto RMM.
"""
import json
import logging
import re

from django.conf import settings
from django.db import transaction
from django.http import HttpResponse, JsonResponse
from django.views.decorators.csrf import csrf_exempt

from integrations.registre import est_actif

from .commun import Bilan, Personne, appliquer_personne, depart
from .models import MembreAnnuaire, SourceAnnuaire, empreinte
from django.utils.translation import gettext as _

log = logging.getLogger("integrations")

SCHEMA_USER = "urn:ietf:params:scim:schemas:core:2.0:User"
SCHEMA_LISTE = "urn:ietf:params:scim:api:messages:2.0:ListResponse"
SCHEMA_ERREUR = "urn:ietf:params:scim:api:messages:2.0:Error"
SCHEMA_PATCH = "urn:ietf:params:scim:api:messages:2.0:PatchOp"
TYPE = "application/scim+json"
MAX = 200


class ErreurScim(Exception):
    def __init__(self, statut, detail, scim_type=None):
        super().__init__(detail)
        self.statut, self.detail, self.scim_type = statut, detail, scim_type


def _reponse(donnees, statut=200):
    return JsonResponse(donnees, status=statut, content_type=TYPE, json_dumps_params={"ensure_ascii": False})


def _erreur(statut, detail, scim_type=None):
    corps = {"schemas": [SCHEMA_ERREUR], "status": str(statut), "detail": detail}
    if scim_type:
        corps["scimType"] = scim_type
    return _reponse(corps, statut)


def _source(request):
    if not est_actif("annuaires"):
        raise ErreurScim(404, _("Connecteur Annuaires clients désactivé."))
    entete = request.headers.get("Authorization", "")
    if not entete.lower().startswith("bearer "):
        raise ErreurScim(401, _("Jeton absent."))
    jeton = entete[7:].strip()
    source = (SourceAnnuaire.objects.select_related("client")
              .filter(jeton_empreinte=empreinte(jeton), active=True, type__in=("scim", "ad")).first()) if jeton else None
    if source is None:
        raise ErreurScim(401, _("Jeton inconnu ou annuaire désactivé."))
    return source


def scim(vue):
    """Authentification, erreurs SCIM, pas de CSRF (appel de machine à machine)."""
    @csrf_exempt
    def enveloppe(request, *args, **kwargs):
        try:
            source = _source(request)
            return vue(request, source, *args, **kwargs)
        except ErreurScim as e:
            reponse = _erreur(e.statut, e.detail, e.scim_type)
            if e.statut == 401:
                reponse["WWW-Authenticate"] = 'Bearer realm="Zapram PSA"'
            return reponse
    enveloppe.__name__ = vue.__name__
    return enveloppe


def _corps(request):
    try:
        corps = json.loads(request.body or b"{}")
    except ValueError as e:
        raise ErreurScim(400, _("JSON invalide."), "invalidSyntax") from e
    if not isinstance(corps, dict):
        raise ErreurScim(400, _("Objet JSON attendu."), "invalidSyntax")
    return corps


def _booleen(valeur):
    if isinstance(valeur, str):
        return valeur.strip().lower() not in ("false", "0", "non", "")
    return bool(valeur)


# --- Ressource User ↔ contact ---------------------------------------------------------------------

def ressource(request, membre):
    c = membre.contact
    corps = {
        "schemas": [SCHEMA_USER], "id": str(membre.uuid), "externalId": membre.id_externe,
        "userName": membre.identifiant or c.email or membre.id_externe, "active": membre.actif,
        "name": {"givenName": c.prenom, "familyName": c.nom, "formatted": str(c)},
        "displayName": str(c), "title": c.role,
        "emails": [{"value": c.email, "type": "work", "primary": True}] if c.email else [],
        "phoneNumbers": ([{"value": c.telephone, "type": "work"}] if c.telephone else [])
        + ([{"value": c.mobile, "type": "mobile"}] if c.mobile else []),
        "meta": {"resourceType": "User",
                 "location": request.build_absolute_uri(f"/integrations/annuaires/scim/v2/Users/{membre.uuid}")},
    }
    return corps


def _email(emails):
    if not isinstance(emails, list):
        return ""
    valides = [e for e in emails if isinstance(e, dict) and e.get("value")]
    choisi = (next((e for e in valides if _booleen(e.get("primary", False))), None)
              or next((e for e in valides if e.get("type") == "work"), None) or (valides[0] if valides else None))
    return choisi["value"] if choisi else ""


def _telephones(numeros, p):
    for n in numeros if isinstance(numeros, list) else []:
        if not isinstance(n, dict) or not n.get("value"):
            continue
        if n.get("type") == "mobile":
            p.mobile = p.mobile or n["value"]
        else:
            p.telephone = p.telephone or n["value"]


def personne_depuis(corps, id_externe=None):
    nom = corps.get("name") if isinstance(corps.get("name"), dict) else {}
    nom_utilisateur = str(corps.get("userName") or "")
    p = Personne(
        id_externe=id_externe or str(corps.get("externalId") or nom_utilisateur),
        email=_email(corps.get("emails")) or (nom_utilisateur if "@" in nom_utilisateur else ""),
        prenom=str(nom.get("givenName") or ""), nom=str(nom.get("familyName") or ""),
        fonction=str(corps.get("title") or ""), identifiant=nom_utilisateur,
        actif=_booleen(corps.get("active", True)))
    if not p.prenom and not p.nom:
        p.nom = str(corps.get("displayName") or "")
    _telephones(corps.get("phoneNumbers"), p)
    return p


def personne_actuelle(membre):
    c = membre.contact
    return Personne(id_externe=membre.id_externe, email=c.email, prenom=c.prenom, nom=c.nom, fonction=c.role,
                    telephone=c.telephone, mobile=c.mobile, identifiant=membre.identifiant, actif=membre.actif)


CHEMINS = {
    "active": "actif", "username": "identifiant", "title": "fonction",
    "name.givenname": "prenom", "name.familyname": "nom",
    'emails[type eq "work"].value': "email", "emails.value": "email",
    'phonenumbers[type eq "work"].value': "telephone", 'phonenumbers[type eq "mobile"].value': "mobile",
}


def _appliquer_valeur(p, chemin, valeur, retirer=False):
    chemin = re.sub(r"^urn:ietf:params:scim:schemas:core:2\.0:user:", "", chemin.strip().lower())
    if chemin == "emails":
        p.email = "" if retirer else _email(valeur)
        return
    if chemin == "phonenumbers":
        if not retirer:
            p.telephone = p.mobile = ""
            _telephones(valeur, p)
        return
    if chemin == "name" and isinstance(valeur, dict):
        for cle, v in valeur.items():
            _appliquer_valeur(p, f"name.{cle}", v, retirer)
        return
    attribut = CHEMINS.get(chemin)
    if attribut is None:
        return  # attribut non suivi par le PSA (extension entreprise, displayName…) : ignoré
    if attribut == "actif":
        p.actif = False if retirer else _booleen(valeur)
    else:
        setattr(p, attribut, "" if retirer or valeur is None else str(valeur))


def appliquer_patch(p, operations):
    if not isinstance(operations, list):
        raise ErreurScim(400, _("Operations attendu."), "invalidSyntax")
    for op in operations:
        if not isinstance(op, dict):
            raise ErreurScim(400, _("Opération invalide."), "invalidSyntax")
        nature = str(op.get("op", "")).lower()
        if nature not in ("add", "replace", "remove"):
            raise ErreurScim(400, (_("Opération « %(get)s » inconnue.") % {"get": op.get('op')}), "invalidSyntax")
        chemin, valeur = op.get("path"), op.get("value")
        if chemin:
            _appliquer_valeur(p, chemin, valeur, retirer=nature == "remove")
        elif isinstance(valeur, dict):
            for cle, v in valeur.items():
                _appliquer_valeur(p, cle, v, retirer=nature == "remove")
    return p


def _enregistrer(source, p):
    bilan = Bilan()
    with transaction.atomic():
        membre = appliquer_personne(source, p, bilan)
    if membre is None:
        raise ErreurScim(400, _("Ce client n'accepte que les contacts déjà présents dans le PSA (même e-mail)."),
                         "invalidValue")
    if membre.actif:
        source.noter(_("SCIM : %(contact)s (actif).") % {"contact": membre.contact})
    else:
        source.noter(_("SCIM : %(contact)s (parti).") % {"contact": membre.contact})
    return membre


# --- Vues -------------------------------------------------------------------------------------------

FILTRE = re.compile(r'^\s*(userName|externalId|emails(?:\.value|\[type eq "work"\]\.value)?)\s+eq\s+"([^"]*)"\s*$', re.I)


@scim
def utilisateurs(request, source):
    if request.method == "POST":
        p = personne_depuis(_corps(request))
        if not p.id_externe:
            raise ErreurScim(400, _("userName ou externalId obligatoire."), "invalidValue")
        if source.membres.filter(id_externe=p.id_externe).exists():
            raise ErreurScim(409, _("Cet utilisateur existe déjà."), "uniqueness")
        membre = _enregistrer(source, p)
        reponse = _reponse(ressource(request, membre), 201)
        reponse["Location"] = ressource(request, membre)["meta"]["location"]
        return reponse
    if request.method != "GET":
        raise ErreurScim(405, _("Méthode non prise en charge."))

    membres = source.membres.select_related("contact").order_by("pk")
    filtre = request.GET.get("filter", "").strip()
    if filtre:
        trouve = FILTRE.match(filtre)
        if not trouve:
            raise ErreurScim(400, _("Filtre non pris en charge (userName, externalId ou emails avec eq)."), "invalidFilter")
        attribut, valeur = trouve.group(1).lower(), trouve.group(2)
        if attribut == "username":
            membres = membres.filter(identifiant__iexact=valeur) | membres.filter(
                identifiant="", contact__email__iexact=valeur)
        elif attribut == "externalid":
            membres = membres.filter(id_externe=valeur)
        else:
            membres = membres.filter(contact__email__iexact=valeur)
    try:
        debut = max(int(request.GET.get("startIndex", 1)), 1)
        nombre = min(max(int(request.GET.get("count", MAX)), 0), MAX)
    except ValueError as e:
        raise ErreurScim(400, _("startIndex et count doivent être des nombres."), "invalidValue") from e
    total = membres.count()
    page = list(membres[debut - 1:debut - 1 + nombre])
    return _reponse({"schemas": [SCHEMA_LISTE], "totalResults": total, "startIndex": debut,
                     "itemsPerPage": len(page), "Resources": [ressource(request, m) for m in page]})


@scim
def utilisateur(request, source, uid):
    membre = MembreAnnuaire.objects.select_related("contact", "source").filter(source=source, uuid=uid).first()
    if membre is None:
        raise ErreurScim(404, _("Utilisateur inconnu."))
    if request.method == "GET":
        return _reponse(ressource(request, membre))
    if request.method == "DELETE":
        if membre.actif:
            with transaction.atomic():
                depart(membre)
            source.noter((_("SCIM : %(contact)s parti.") % {"contact": membre.contact}))
        return HttpResponse(status=204)
    if request.method == "PUT":
        p = personne_depuis(_corps(request), id_externe=membre.id_externe)
    elif request.method == "PATCH":
        corps = _corps(request)
        p = appliquer_patch(personne_actuelle(membre), corps.get("Operations") or corps.get("operations"))
    else:
        raise ErreurScim(405, _("Méthode non prise en charge."))
    membre = _enregistrer(source, p)
    return _reponse(ressource(request, membre))


@scim
def groupes(request, source):
    if request.method == "GET":
        return _reponse({"schemas": [SCHEMA_LISTE], "totalResults": 0, "startIndex": 1, "itemsPerPage": 0,
                         "Resources": []})
    raise ErreurScim(501, _("Les groupes ne sont pas synchronisés : désactiver leur provisionnement côté client."))


@csrf_exempt
def configuration(request):
    return _reponse({
        "schemas": ["urn:ietf:params:scim:schemas:core:2.0:ServiceProviderConfig"],
        "documentationUri": settings.SUPPORT_CRM_URL,
        "patch": {"supported": True}, "bulk": {"supported": False, "maxOperations": 0, "maxPayloadSize": 0},
        "filter": {"supported": True, "maxResults": MAX}, "changePassword": {"supported": False},
        "sort": {"supported": False}, "etag": {"supported": False},
        "authenticationSchemes": [{"type": "oauthbearertoken", "name": _("Jeton du client"),
                                   "description": _("Jeton propre au client, généré sur sa fiche dans Zapram PSA.")}],
    })


@csrf_exempt
def types_ressources(request):
    return _reponse({"schemas": [SCHEMA_LISTE], "totalResults": 1, "Resources": [{
        "schemas": ["urn:ietf:params:scim:schemas:core:2.0:ResourceType"], "id": "User", "name": "User",
        "endpoint": "/Users", "schema": SCHEMA_USER}]})


@csrf_exempt
def schemas(request):
    return _reponse({"schemas": [SCHEMA_LISTE], "totalResults": 1, "Resources": [{
        "id": SCHEMA_USER, "name": "User", "description": _("Contact du client dans Zapram PSA"),
        "attributes": [{"name": n, "type": "string", "multiValued": False, "required": n == "userName"}
                       for n in ("userName", "externalId", "title", "displayName")]}]})
