"""Client de l'API de Docuseal (édition libre 3.3.x), à l'adresse réglée dans le connecteur.

Authentification : en-tête X-Auth-Token (jeton d'API d'un utilisateur Docuseal, Réglages › API).
L'édition libre ne sait pas recevoir un PDF par l'API (réservé à l'offre Pro) : le PDF est importé par
l'écran de Docuseal (« /new?url=… »), puis le PSA retrouve le modèle, l'ajuste et envoie la demande.
"""
from urllib.parse import urlencode

from django.conf import settings

# Adresse de l'instance Docuseal proposée par défaut (variable DOCUSEAL_URL) ; se règle aussi à l'écran.
URL_DEFAUT = settings.DOCUSEAL_URL


class Api:
    def __init__(self, connecteur, jeton, url=URL_DEFAUT):
        self.c = connecteur
        self.jeton = jeton
        self.url = (url or URL_DEFAUT).rstrip("/")

    def _appel(self, methode, chemin, **kw):
        return self.c.requete(methode, f"{self.url}/api{chemin}", entetes={"X-Auth-Token": self.jeton}, **kw)

    # --- Compte -------------------------------------------------------------------------------
    def moi(self):
        return self._appel("GET", "/user")

    # --- Modèles (un par devis importé) ---------------------------------------------------------
    def modeles(self, q="", limite=50):
        reponse = self._appel("GET", "/templates", params={"q": q, "limit": limite})
        return reponse.get("data", []) if isinstance(reponse, dict) else reponse

    def modele(self, modele_id):
        return self._appel("GET", f"/templates/{modele_id}")

    def modifier_modele(self, modele_id, corps):
        return self._appel("PUT", f"/templates/{modele_id}", json_corps=corps)

    # --- Demandes de signature ----------------------------------------------------------------
    def creer_soumission(self, corps):
        """POST /submissions : renvoie la liste des signataires créés (avec submission_id)."""
        return self._appel("POST", "/submissions", json_corps=corps)

    def soumissions(self, modele_id, limite=20):
        """Demandes créées sur un modèle (y compris celles envoyées depuis l'écran de Sign)."""
        reponse = self._appel("GET", "/submissions", params={"template_id": modele_id, "limit": limite})
        return reponse.get("data", []) if isinstance(reponse, dict) else reponse

    def soumission(self, soumission_id):
        return self._appel("GET", f"/submissions/{soumission_id}")

    def archiver_soumission(self, soumission_id):
        return self._appel("DELETE", f"/submissions/{soumission_id}")

    def telecharger(self, url):
        """Octets d'un document signé ou de la piste d'audit (adresses fournies par Docuseal)."""
        return self.c.requete("GET", url, entetes={"X-Auth-Token": self.jeton, "Accept": "*/*"}, brut=True,
                              timeout=60)

    # --- Écran d'import (navigateur de l'utilisateur) --------------------------------------------
    def adresse_import(self, url_pdf, nom_fichier):
        """Page de Docuseal qui propose d'importer le PDF depuis son adresse (un clic : « Importer »)."""
        return f"{self.url}/new?" + urlencode({"url": url_pdf, "filename": nom_fichier})
