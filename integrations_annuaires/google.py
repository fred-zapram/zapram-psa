"""Lecture des utilisateurs d'un domaine Google Workspace (Admin SDK, Directory API).

Un compte de service Google appartenant à l'exploitant du PSA, avec délégation au niveau du domaine : l'administrateur
de chaque client autorise son ID client dans sa console (Sécurité › Contrôle des accès et des données ›
Commandes des API › Délégation au niveau du domaine) pour les deux portées en lecture seule ci-dessous.
Clé du compte de service (JSON) : variable INTEGRATION_ANNUAIRES_GOOGLE_CLE (JSON brut ou base64).
"""
import base64
import binascii
import json
import time
import urllib.parse

from integrations.base import ErreurConfiguration, ErreurConnecteur

from .commun import Personne
from django.utils.translation import gettext as _

JETON = "https://oauth2.googleapis.com/token"
ANNUAIRE = "https://admin.googleapis.com/admin/directory/v1"
PORTEES = ("https://www.googleapis.com/auth/admin.directory.user.readonly "
           "https://www.googleapis.com/auth/admin.directory.group.member.readonly")


def cle_compte_service(connecteur):
    brut = connecteur.secret("google_cle").strip()
    if not brut.startswith("{"):
        try:
            brut = base64.b64decode(brut).decode()
        except (binascii.Error, UnicodeDecodeError) as e:
            raise ErreurConfiguration(_("Clé Google illisible : JSON du compte de service attendu (brut ou en base64).")) from e
    try:
        cle = json.loads(brut)
    except ValueError as e:
        raise ErreurConfiguration(_("Clé Google illisible : JSON du compte de service attendu.")) from e
    if not cle.get("client_email") or not cle.get("private_key"):
        raise ErreurConfiguration(_("Clé Google incomplète (client_email ou private_key absent)."))
    return cle


def id_client_delegation(connecteur):
    """ID client (numérique) à autoriser par l'administrateur Google du client."""
    try:
        return cle_compte_service(connecteur).get("client_id", "")
    except ErreurConnecteur:
        return ""


def jeton(connecteur, source):
    import jwt  # PyJWT, installé avec mozilla-django-oidc

    if not source.admin_google:
        raise ErreurConnecteur(_("Administrateur Google du client à renseigner sur sa fiche."))
    cle = cle_compte_service(connecteur)
    maintenant = int(time.time())
    assertion = jwt.encode({"iss": cle["client_email"], "sub": source.admin_google, "scope": PORTEES,
                            "aud": JETON, "iat": maintenant, "exp": maintenant + 3600},
                           cle["private_key"], algorithm="RS256")
    reponse = connecteur.requete("POST", JETON, donnees={
        "grant_type": "urn:ietf:params:oauth:grant-type:jwt-bearer", "assertion": assertion})
    if not reponse.get("access_token"):
        raise ErreurConnecteur(_("Google n'a pas délivré de jeton : délégation du client à vérifier."))
    return reponse["access_token"]


def _pages(connecteur, url, cle, liste):
    jeton_page = None
    while True:
        page = connecteur.requete("GET", url + (f"&pageToken={urllib.parse.quote(jeton_page)}" if jeton_page else ""),
                                  jeton=cle)
        yield from page.get(liste, []) or []
        jeton_page = page.get("nextPageToken")
        if not jeton_page:
            return


def personne(u):
    nom = u.get("name") or {}
    telephones = u.get("phones") or []
    fixe = next((t.get("value") for t in telephones if t.get("type") in ("work", "main")), "")
    mobile = next((t.get("value") for t in telephones if t.get("type") in ("mobile", "work_mobile")), "")
    organisations = u.get("organizations") or []
    fonction = next((o.get("title") for o in organisations if o.get("primary") and o.get("title")), "") or \
        next((o.get("title") for o in organisations if o.get("title")), "")
    return Personne(id_externe=u["id"], email=u.get("primaryEmail") or "", prenom=nom.get("givenName") or "",
                    nom=nom.get("familyName") or "", fonction=fonction or "", telephone=fixe or "",
                    mobile=mobile or "", identifiant=u.get("primaryEmail") or "",
                    actif=not (u.get("suspended") or u.get("archived")), donnees={"ou": u.get("orgUnitPath") or ""})


def utilisateurs(connecteur, source):
    cle = jeton(connecteur, source)
    tous = [personne(u) for u in _pages(
        connecteur, f"{ANNUAIRE}/users?customer=my_customer&maxResults=500&projection=basic", cle, "users")
        if u.get("id")]
    groupe = source.groupe.strip()
    if not groupe:
        return tous
    url = f"{ANNUAIRE}/groups/{urllib.parse.quote(groupe)}/members?maxResults=200&includeDerivedMembership=true"
    membres = {m.get("id") for m in _pages(connecteur, url, cle, "members") if m.get("type") == "USER"}
    return [p for p in tous if p.id_externe in membres]


def tester(connecteur, source):
    cle = jeton(connecteur, source)
    page = connecteur.requete("GET", f"{ANNUAIRE}/users?customer=my_customer&maxResults=1", jeton=cle)
    domaine = (page.get("users") or [{}])[0].get("primaryEmail", "").split("@")[-1]
    if domaine:
        return _("Connecté à l'annuaire Google Workspace de %(domaine)s.") % {"domaine": domaine}
    return _("Connecté à l'annuaire Google Workspace.")
