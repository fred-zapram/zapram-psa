"""Microsoft Graph pour Intune : jeton d'application par locataire, appareils gérés (pagination nextLink)."""
from datetime import datetime

from integrations.base import ErreurConnecteur
from django.utils.translation import gettext as _

GRAPH = "https://graph.microsoft.com/v1.0"
CHAMPS = ("id,deviceName,operatingSystem,osVersion,manufacturer,model,serialNumber,userDisplayName,"
          "userPrincipalName,emailAddress,complianceState,isEncrypted,lastSyncDateTime")


def horodatage(valeur):
    if not valeur or str(valeur).startswith("0001-"):
        return None
    try:
        return datetime.fromisoformat(str(valeur).replace("Z", "+00:00"))
    except ValueError:
        return None


class ClientGraph:
    def __init__(self, connecteur, locataire):
        self.c = connecteur
        self.locataire = locataire
        self._jeton = None

    def jeton(self):
        if self._jeton is None:
            reponse = self.c.requete(
                "POST", f"https://login.microsoftonline.com/{self.locataire}/oauth2/v2.0/token",
                donnees={"client_id": self.c.reglage("client_id"), "client_secret": self.c.secret("secret"),
                         "scope": "https://graph.microsoft.com/.default", "grant_type": "client_credentials"})
            self._jeton = reponse.get("access_token")
            if not self._jeton:
                raise ErreurConnecteur(_("Microsoft n'a pas donné de jeton : consentement de l'administrateur "
                                       "du client à vérifier."))
        return self._jeton

    def appareils(self, limite_pages=200):
        url = f"{GRAPH}/deviceManagement/managedDevices?$select={CHAMPS}&$top=200"
        for _x in range(limite_pages):
            page = self.c.requete("GET", url, jeton=self.jeton())
            yield from page.get("value") or []
            url = page.get("@odata.nextLink")
            if not url:
                return
