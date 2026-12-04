"""Lecture des utilisateurs d'un locataire Microsoft 365 / Entra ID par Microsoft Graph.

Une seule application Entra « multi-locataire » appartenant à l'exploitant du PSA, avec les permissions
d'application User.Read.All et GroupMember.Read.All. L'administrateur de chaque client y consent
une fois (lien de consentement affiché sur la fiche client) ; le PSA ne connaît que l'ID ou le
domaine du locataire du client. Secret de l'application : variable INTEGRATION_ANNUAIRES_ENTRA_SECRET.
"""
import re
import urllib.parse

from integrations.base import ErreurConfiguration, ErreurConnecteur

from .commun import Personne
from django.utils.translation import gettext as _

CONNEXION = "https://login.microsoftonline.com"
GRAPH = "https://graph.microsoft.com/v1.0"
CHAMPS = ("id,givenName,surname,displayName,mail,userPrincipalName,jobTitle,businessPhones,"
          "mobilePhone,accountEnabled,userType")
GUID = re.compile(r"^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$", re.I)
LOCATAIRE = re.compile(r"^[A-Za-z0-9.-]{3,200}$")


def _id_application(connecteur):
    client_id = (connecteur.reglage("entra_client_id") or "").strip()
    if not client_id:
        raise ErreurConfiguration(_("ID de votre application Entra à renseigner dans Réglages › Intégrations."))
    return client_id


def _locataire(source):
    locataire = (source.locataire or "").strip()
    if not LOCATAIRE.match(locataire):
        raise ErreurConnecteur(_("Locataire Entra ID absent ou invalide sur la fiche du client."))
    return locataire


def lien_consentement(connecteur, source):
    """Lien à envoyer à l'administrateur Microsoft 365 du client (consentement unique, en lecture seule)."""
    try:
        client_id = _id_application(connecteur)
    except ErreurConfiguration:
        return ""
    locataire = (source.locataire or "").strip() if LOCATAIRE.match((source.locataire or "").strip()) else "organizations"
    params = {"client_id": client_id, "redirect_uri": connecteur.reglage("entra_url_retour")}
    return f"{CONNEXION}/{locataire}/adminconsent?" + urllib.parse.urlencode(params)


def jeton(connecteur, source):
    reponse = connecteur.requete(
        "POST", f"{CONNEXION}/{_locataire(source)}/oauth2/v2.0/token",
        donnees={"client_id": _id_application(connecteur), "client_secret": connecteur.secret("entra_secret"),
                 "scope": "https://graph.microsoft.com/.default", "grant_type": "client_credentials"})
    if not reponse.get("access_token"):
        raise ErreurConnecteur(_("Entra ID n'a pas délivré de jeton : consentement de l'administrateur du client à vérifier."))
    return reponse["access_token"]


def _pages(connecteur, url, cle):
    while url:
        page = connecteur.requete("GET", url, jeton=cle)
        yield from page.get("value", [])
        url = page.get("@odata.nextLink")


def _id_groupe(connecteur, cle, groupe):
    if GUID.match(groupe):
        return groupe
    nom = groupe.replace("'", "''")
    url = f"{GRAPH}/groups?" + urllib.parse.urlencode({"$filter": f"displayName eq '{nom}'", "$select": "id"})
    trouves = list(_pages(connecteur, url, cle))
    if not trouves:
        raise ErreurConnecteur((_("Groupe « %(groupe)s » introuvable dans l'annuaire Entra ID du client.") % {"groupe": groupe}))
    return trouves[0]["id"]


def personne(u):
    upn = u.get("userPrincipalName") or ""
    email = u.get("mail") or ("" if "#EXT#" in upn else upn)
    telephones = u.get("businessPhones") or []
    nom = u.get("surname") or ""
    prenom = u.get("givenName") or ""
    if not nom and not prenom:
        nom = u.get("displayName") or ""
    return Personne(id_externe=u["id"], email=email, prenom=prenom, nom=nom, fonction=u.get("jobTitle") or "",
                    telephone=telephones[0] if telephones else "", mobile=u.get("mobilePhone") or "",
                    identifiant=upn, actif=bool(u.get("accountEnabled", True)),
                    donnees={"upn": upn, "affichage": u.get("displayName") or ""})


def utilisateurs(connecteur, source):
    """Personnes du locataire (ou du groupe), invités exclus."""
    cle = jeton(connecteur, source)
    select = urllib.parse.urlencode({"$select": CHAMPS, "$top": 999})
    if source.groupe.strip():
        gid = _id_groupe(connecteur, cle, source.groupe.strip())
        url = f"{GRAPH}/groups/{gid}/transitiveMembers/microsoft.graph.user?{select}"
    else:
        url = f"{GRAPH}/users?{select}"
    return [personne(u) for u in _pages(connecteur, url, cle)
            if u.get("id") and (u.get("userType") or "Member") == "Member"]


def tester(connecteur, source):
    cle = jeton(connecteur, source)
    org = connecteur.requete("GET", f"{GRAPH}/organization?$select=displayName", jeton=cle).get("value") or [{}]
    return (_("Connecté à l'annuaire Microsoft 365 de %(valeur)s.") % {"valeur": org[0].get('displayName') or source.locataire})
