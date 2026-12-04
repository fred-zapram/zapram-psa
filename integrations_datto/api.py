"""Client de l'API REST v2 de Datto RMM (lecture des sites, appareils et alertes).

Authentification : clé et secret d'API d'un utilisateur Datto RMM, échangés
contre un jeton OAuth (valable 100 h) sur la plateforme du compte.
Seules des requêtes de lecture partent, plus « résoudre une alerte ».
"""
import base64
import json
import time
import urllib.error
import urllib.parse
import urllib.request
from datetime import UTC, datetime

from integrations.base import ErreurConnecteur
from django.utils.translation import gettext as _, gettext_lazy

PLATEFORMES = {
    "merlot": gettext_lazy("Merlot (Europe, Irlande)"),
    "pinotage": gettext_lazy("Pinotage (Europe, Irlande)"),
    "concord": gettext_lazy("Concord (États-Unis Est)"),
    "vidal": gettext_lazy("Vidal (États-Unis Est)"),
    "zinfandel": gettext_lazy("Zinfandel (États-Unis Ouest)"),
    "syrah": gettext_lazy("Syrah (Asie-Pacifique)"),
}

# Client OAuth public documenté par Datto pour l'API (pas un secret).
CLIENT_PUBLIC = ("public-client", "public")
TAILLE_PAGE = 250
DUREE_JETON = 90 * 3600  # Datto donne 100 h ; on renouvelle avant.


class ErreurDatto(ErreurConnecteur):
    pass


class AccesRefuse(ErreurDatto):
    pass


class TropDeRequetes(ErreurDatto):
    pass


def url_plateforme(plateforme):
    if plateforme not in PLATEFORMES:
        raise ErreurDatto((_("Plateforme Datto RMM inconnue : %(plateforme)s") % {"plateforme": plateforme}))
    return f"https://{plateforme}-api.centrastage.net"


def horodatage(valeur):
    """Les dates de Datto arrivent en millisecondes depuis 1970 (UTC), parfois en texte ISO."""
    if valeur in (None, "", 0):
        return None
    try:
        return datetime.fromtimestamp(int(valeur) / 1000, tz=UTC)
    except (TypeError, ValueError, OverflowError, OSError):
        pass
    try:
        d = datetime.fromisoformat(str(valeur).replace("Z", "+00:00"))
    except ValueError:
        return None
    return d if d.tzinfo else d.replace(tzinfo=UTC)


class ClientDatto:
    def __init__(self, plateforme, cle, secret, delai=20, ouvrir=None, dormir=time.sleep):
        self.racine = url_plateforme(plateforme)
        self.cle, self.secret = cle, secret
        self.delai = delai
        self._ouvrir = ouvrir or urllib.request.urlopen
        self._dormir = dormir
        self._jeton = None
        self._jeton_expire = 0

    # --- Transport -----------------------------------------------------------
    def _envoyer(self, requete):
        try:
            with self._ouvrir(requete, timeout=self.delai) as rep:
                corps = rep.read()
        except urllib.error.HTTPError as e:
            if e.code == 429:
                raise TropDeRequetes(_("Datto RMM limite le nombre de requêtes (HTTP 429).")) from e
            if e.code in (400, 401, 403):
                raise AccesRefuse((_("Datto RMM refuse l'accès (HTTP %(code)s) : vérifiez la clé, le secret et que l'accès API est activé pour cet utilisateur.") % {"code": e.code})) from e
            raise ErreurDatto((_("Datto RMM a répondu HTTP %(code)s.") % {"code": e.code})) from e
        except (urllib.error.URLError, TimeoutError, OSError) as e:
            raise ErreurDatto((_("Datto RMM injoignable : %(erreur)s") % {"erreur": getattr(e, 'reason', e)})) from e
        if not corps:
            return {}
        try:
            return json.loads(corps)
        except ValueError as e:
            raise ErreurDatto(_("Réponse illisible de Datto RMM.")) from e

    def jeton(self):
        if self._jeton and time.time() < self._jeton_expire:
            return self._jeton
        if not self.cle or not self.secret:
            raise AccesRefuse(_("Clé ou secret d'API Datto RMM manquant."))
        donnees = urllib.parse.urlencode(
            {"grant_type": "password", "username": self.cle, "password": self.secret}).encode()
        auth = base64.b64encode(":".join(CLIENT_PUBLIC).encode()).decode()
        req = urllib.request.Request(
            f"{self.racine}/auth/oauth/token", data=donnees, method="POST",
            headers={"Authorization": f"Basic {auth}", "Content-Type": "application/x-www-form-urlencoded",
                     "Accept": "application/json"})
        rep = self._envoyer(req)
        if not rep.get("access_token"):
            raise AccesRefuse(_("Datto RMM n'a pas délivré de jeton."))
        self._jeton = rep["access_token"]
        self._jeton_expire = time.time() + min(int(rep.get("expires_in") or DUREE_JETON), DUREE_JETON)
        return self._jeton

    def requete(self, chemin, methode="GET", params=None, essais=2):
        url = chemin if chemin.startswith("http") else f"{self.racine}/api{chemin}"
        if params:
            url += ("&" if "?" in url else "?") + urllib.parse.urlencode(params)
        if not url.startswith(self.racine + "/"):
            raise ErreurDatto(_("Adresse de pagination inattendue."))
        for essai in range(essais):
            req = urllib.request.Request(url, method=methode, data=b"" if methode == "POST" else None,
                                         headers={"Authorization": f"Bearer {self.jeton()}",
                                                  "Accept": "application/json"})
            try:
                return self._envoyer(req)
            except TropDeRequetes:
                # Datto demande d'attendre une minute ; au-delà, il bloque l'adresse IP.
                if essai < essais - 1:
                    self._dormir(60)
                    continue
                raise
            except AccesRefuse as e:
                if getattr(e.__cause__, "code", None) == 401 and essai == 0:
                    self._jeton = None  # jeton révoqué ou expiré : on en redemande un
                    continue
                raise
        raise ErreurDatto(_("Datto RMM limite le nombre de requêtes ; nouvel essai à la prochaine synchronisation."))

    def pages(self, chemin, cle_liste):
        """Parcourt une liste paginée (pageDetails.nextPageUrl)."""
        url, params = chemin, {"max": TAILLE_PAGE}
        for _x in range(1000):
            rep = self.requete(url, params=params)
            yield from rep.get(cle_liste) or []
            suivante = (rep.get("pageDetails") or {}).get("nextPageUrl")
            if not suivante:
                return
            url, params = suivante, None

    # --- Lectures --------------------------------------------------------------
    def statut_systeme(self):
        """Ne demande pas de jeton : vérifie seulement que la plateforme répond."""
        return self._envoyer(urllib.request.Request(f"{self.racine}/api/v2/system/status",
                                                    headers={"Accept": "application/json"}))

    def compte(self):
        return self.requete("/v2/account")

    def sites(self):
        return list(self.pages("/v2/account/sites", "sites"))

    def appareils_du_site(self, site_uid):
        return list(self.pages(f"/v2/site/{urllib.parse.quote(site_uid)}/devices", "devices"))

    def alertes_ouvertes(self):
        return list(self.pages("/v2/account/alerts/open", "alerts"))

    def resoudre_alerte(self, alerte_uid):
        return self.requete(f"/v2/alert/{urllib.parse.quote(alerte_uid)}/resolve", methode="POST")
