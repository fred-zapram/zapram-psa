"""Client de l'API Mosyle Business (MDM Apple), version 1.

Fonctionnement de l'API (documentation Mosyle, « Organisation > API Integration ») :
- un jeton d'accès (accessToken) est créé dans la console Mosyle ;
- depuis le 8 février 2024, chaque appel exige aussi un JWT : POST /login avec l'e-mail et le
  mot de passe d'un administrateur Mosyle, le JWT revient dans l'en-tête « Authorization » de la
  réponse et vaut environ 24 h ;
- toutes les opérations sont des POST JSON ; la liste des appareils est paginée par système
  (mac, ios, tvos, visionos).

Les sources publiques divergent sur quelques détails (accessToken en en-tête ou dans le corps,
réponse sous forme d'objet ou de liste). Le client envoie donc le jeton aux deux endroits et
accepte les deux formes de réponse.

Le JWT revenant dans un en-tête de réponse, ce client a son propre transport (Connecteur.requete
ne rend que le corps). Rien n'est écrit sur le disque ni dans les journaux : les identifiants viennent
des secrets du connecteur (secrets du serveur) ou du coffre 1Password du client, et ne servent qu'en mémoire.
"""
import json
import time
from dataclasses import dataclass
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen

from integrations.base import ErreurConnecteur
from django.utils.translation import gettext as _
from django.utils.translation import ngettext

URL_PAR_DEFAUT = "https://businessapi.mosyle.com/v1"
SYSTEMES = ("mac", "ios", "tvos", "visionos")
TAILLE_PAGE = 200
PAGES_MAX = 100  # garde-fou : 20 000 appareils par système
DUREE_JWT = 23 * 3600  # renouvelé un peu avant les 24 h annoncées

# Colonnes demandées : seulement ce que le PSA affiche (pas de localisation ni de code de déverrouillage).
COLONNES = [
    "deviceudid", "serial_number", "device_name", "device_model", "model_name", "os", "osversion",
    "device_type", "asset_tag", "userid", "username", "useremail", "tags", "date_last_beat",
    "is_supervised", "enrollment_type", "available_disk", "total_disk", "battery",
]


class ErreurMosyle(ErreurConnecteur):
    pass


@dataclass(frozen=True)
class Identifiants:
    jeton_acces: str
    email: str
    mot_de_passe: str
    url: str = URL_PAR_DEFAUT

    def complets(self):
        return bool(self.jeton_acces and self.email and self.mot_de_passe)


class ClientMosyle:
    def __init__(self, identifiants, delai=20):
        if not identifiants.complets():
            raise ErreurMosyle(_("Identifiants Mosyle incomplets (jeton d'accès, e-mail et mot de passe)."))
        self.ids = identifiants
        self.racine = (identifiants.url or URL_PAR_DEFAUT).rstrip("/")
        self.delai = delai
        self._jwt = ""
        self._jwt_expire = 0.0

    # --- Transport --------------------------------------------------------------------
    def _post(self, chemin, corps, jwt=None):
        entetes = {"Content-Type": "application/json", "Accept": "application/json", "User-Agent": "Zapram-PSA",
                   "accessToken": self.ids.jeton_acces}
        if jwt:
            entetes["Authorization"] = jwt if jwt.lower().startswith("bearer ") else f"Bearer {jwt}"
        donnees = json.dumps({"accessToken": self.ids.jeton_acces, **corps}).encode()
        req = Request(f"{self.racine}/{chemin.lstrip('/')}", data=donnees, headers=entetes, method="POST")
        try:
            with urlopen(req, timeout=self.delai) as r:  # noqa: S310 (URL fixée par les réglages)
                brut = r.read()
                return (json.loads(brut) if brut else None), r.headers
        except HTTPError as e:
            if e.code in (401, 403):
                raise ErreurMosyle(_("Mosyle a refusé les identifiants (jeton d'accès ou compte administrateur).")) from e
            if e.code == 429:
                raise ErreurMosyle(_("Mosyle limite le nombre d'appels : réessayer dans quelques minutes.")) from e
            raise ErreurMosyle((_("Mosyle a répondu %(code)s.") % {"code": e.code})) from e
        except (URLError, TimeoutError, OSError) as e:
            raise ErreurMosyle(_("API Mosyle injoignable.")) from e
        except ValueError as e:
            raise ErreurMosyle(_("Réponse de Mosyle illisible.")) from e

    def connexion(self):
        """Obtient le JWT (en-tête Authorization de la réponse à /login)."""
        if self._jwt and time.monotonic() < self._jwt_expire:
            return self._jwt
        reponse, entetes = self._post("login", {"email": self.ids.email, "password": self.ids.mot_de_passe})
        jwt = (entetes.get("Authorization") or "").strip()
        if not jwt:
            raise ErreurMosyle(_message_erreur(reponse) or _("Connexion Mosyle refusée (pas de jeton en retour)."))
        self._jwt, self._jwt_expire = jwt, time.monotonic() + DUREE_JWT
        return jwt

    def operation(self, chemin, corps):
        reponse, _ = self._post(chemin, corps, jwt=self.connexion())
        return reponse

    # --- Opérations -------------------------------------------------------------------
    def appareils(self, systeme):
        """Tous les appareils d'un système (mac, ios, tvos, visionos), page après page."""
        tous = []
        for page in range(1, PAGES_MAX + 1):
            reponse = self.operation("listdevices", {"options": {
                "os": systeme, "page": page, "page_size": TAILLE_PAGE, "specific_columns": COLONNES}})
            bloc, statut = _bloc(reponse)
            if _erreur_element(reponse):
                raise ErreurMosyle(_erreur_element(reponse))
            if statut in ("DEVICES_NOTFOUND", "NO_DEVICES"):
                break
            if statut not in ("", "OK"):
                raise ErreurMosyle(_message_erreur(reponse) or (_("Mosyle : %(statut)s.") % {"statut": statut}))
            lot = bloc.get("devices") or []
            tous.extend(lot)
            total = _entier(bloc.get("rows"))
            taille = _entier(bloc.get("page_size")) or TAILLE_PAGE
            if not lot or len(lot) < taille or (total is not None and page * taille >= total):
                break
        return tous

    def tous_les_appareils(self):
        return [dict(a, os=a.get("os") or systeme) for systeme in SYSTEMES for a in self.appareils(systeme)]

    def tester(self):
        """Connexion + première page des Mac : (ok, message) pour le bouton « Tester »."""
        try:
            self.connexion()
            n = len(self.appareils("mac"))
        except ErreurMosyle as e:
            return False, str(e)
        return True, (ngettext("Connexion Mosyle réussie (%(n)s Mac visible).", "Connexion Mosyle réussie (%(n)s Mac visibles).", n) % {"n": n})


def _bloc(reponse):
    """(bloc de données, statut) que la réponse soit {"response": {...}} ou {"response": [{...}]}."""
    if not isinstance(reponse, dict):
        return {}, ""
    bloc = reponse.get("response")
    if isinstance(bloc, list):
        bloc = bloc[0] if bloc else {}
    if not isinstance(bloc, dict):
        bloc = {}
    statut = str(bloc.get("status") or "").upper()
    if not statut and str(reponse.get("status") or "OK").upper() != "OK":
        statut = str(reponse.get("status")).upper()
    return bloc, statut


def _erreur_element(reponse):
    """Mosyle peut répondre status « OK » avec des éléments en erreur (ex. INVALID_DATA)."""
    if not isinstance(reponse, dict):
        return ""
    for e in reponse.get("elements") or []:
        if isinstance(e, dict) and str(e.get("status", "")).upper() not in ("", "OK"):
            return (_("Mosyle : %(valeur)s.") % {"valeur": e.get('info') or e.get('status')})
    return ""


def _message_erreur(reponse):
    if not isinstance(reponse, dict):
        return ""
    if _erreur_element(reponse):
        return _erreur_element(reponse)
    bloc, _ = _bloc(reponse)
    return str(bloc.get("info") or reponse.get("message") or "")


def _entier(v):
    try:
        return int(str(v).strip().strip("'\""))
    except (TypeError, ValueError):
        return None
