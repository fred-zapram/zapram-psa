"""Jamf Pro API : jeton OAuth (client API), sites, inventaire des Mac et des mobiles (pagination page/page-size)."""
from datetime import datetime

from integrations.base import ErreurConnecteur
from django.utils.translation import gettext as _

TAILLE_PAGE = 100


def horodatage(valeur):
    if not valeur:
        return None
    try:
        return datetime.fromisoformat(str(valeur).replace("Z", "+00:00"))
    except ValueError:
        return None


class ClientJamf:
    def __init__(self, connecteur):
        self.c = connecteur
        self.url = (connecteur.reglage("url") or "").rstrip("/")
        self._jeton = None

    def jeton(self):
        if self._jeton is None:
            reponse = self.c.requete("POST", f"{self.url}/api/oauth/token", donnees={
                "client_id": self.c.reglage("client_id"), "client_secret": self.c.secret("secret"),
                "grant_type": "client_credentials"})
            self._jeton = reponse.get("access_token")
            if not self._jeton:
                raise ErreurConnecteur(_("Jamf Pro n'a pas donné de jeton : client API à vérifier."))
        return self._jeton

    def get(self, chemin, params=None):
        return self.c.requete("GET", f"{self.url}{chemin}", jeton=self.jeton(), params=params)

    def _pages(self, chemin, params, limite=500):
        for page in range(limite):
            reponse = self.get(chemin, {**params, "page": page, "page-size": TAILLE_PAGE})
            resultats = reponse.get("results") or []
            yield from resultats
            if len(resultats) < TAILLE_PAGE or (page + 1) * TAILLE_PAGE >= (reponse.get("totalCount") or 0):
                return

    def version(self):
        return (self.get("/api/v1/jamf-pro-version") or {}).get("version") or "?"

    def sites(self):
        reponse = self.get("/api/v1/sites")
        return reponse if isinstance(reponse, list) else reponse.get("results") or []

    def ordinateurs(self):
        return self._pages("/api/v1/computers-inventory", {
            "section": ["GENERAL", "HARDWARE", "OPERATING_SYSTEM", "USER_AND_LOCATION"]})

    def mobiles(self):
        return self._pages("/api/v2/mobile-devices/detail", {"section": ["GENERAL", "HARDWARE", "USER_AND_LOCATION"]})
