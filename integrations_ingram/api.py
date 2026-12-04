"""Client de l'API Reseller d'Ingram Micro (Xvantage, v6).

Documentation : https://developer.ingrammicro.com/reseller (et les SDK xi-sdk-resellers).

- Jeton OAuth 2 « client credentials » : POST /oauth/oauth20/token (formulaire grant_type, client_id,
  client_secret). Il vaut 24 h : on le garde en cache jusqu'à une minute avant son expiration.
- En-têtes de chaque appel : Authorization Bearer, IM-CustomerNumber (numéro de compte revendeur),
  IM-CountryCode (FR), IM-CorrelationID (identifiant unique de l'appel, 32 caractères au plus),
  IM-SenderID (nom de l'application appelante).
- Bac à sable : même hôte, préfixe /sandbox devant les chemins de l'API (pas devant celui du jeton).

Les réponses sont en camelCase ; les SDK Python montrent les mêmes champs en snake_case :
`val()` accepte les deux écritures pour ne pas dépendre de ce détail.
"""
import re
import uuid

from django.core.cache import cache

from integrations.base import ErreurConnecteur
from django.utils.translation import gettext as _

HOTE = "https://api.ingrammicro.com:443"
CHEMIN_JETON = "/oauth/oauth20/token"
MAX_PRIX_DISPO = 50  # produits par appel « priceandavailability »


def _snake(nom):
    return re.sub(r"(?<!^)(?=[A-Z])", "_", nom).lower()


def val(donnees, *noms, defaut=None):
    """Premier champ présent parmi `noms` (camelCase, ou son équivalent snake_case)."""
    if not isinstance(donnees, dict):
        return defaut
    for nom in noms:
        for cle in (nom, _snake(nom)):
            if donnees.get(cle) not in (None, ""):
                return donnees[cle]
    return defaut


def liste(donnees, *noms):
    v = val(donnees, *noms, defaut=[])
    return v if isinstance(v, list) else []


class ClientIngram:
    """Appels à l'API, au nom d'un connecteur (réglages, secrets et requête HTTP du socle)."""

    def __init__(self, connecteur):
        self.c = connecteur

    # --- Adresses et authentification ---------------------------------------------------------
    @property
    def bac_a_sable(self):
        return self.c.reglage("environnement") == "sandbox"

    def url(self, chemin):
        return HOTE + ("/sandbox" if self.bac_a_sable else "") + chemin

    def _cle_cache(self):
        # Le jeton dépend du compte et de l'environnement ; l'identifiant n'apparaît pas en clair.
        empreinte = uuid.uuid5(uuid.NAMESPACE_URL, f"{self.c.secret('client_id')}|{self.bac_a_sable}").hex
        return f"integrations_ingram:jeton:{empreinte}"

    def jeton(self, renouveler=False):
        cle = self._cle_cache()
        if not renouveler and (j := cache.get(cle)):
            return j
        reponse = self.c.requete("POST", HOTE + CHEMIN_JETON, donnees={
            "grant_type": "client_credentials",
            "client_id": self.c.secret("client_id"),
            "client_secret": self.c.secret("client_secret"),
        })
        j = reponse.get("access_token")
        if not j:
            raise ErreurConnecteur(_("Ingram Micro n'a pas délivré de jeton : identifiants à vérifier."))
        try:
            duree = int(reponse.get("expires_in") or 0)
        except (TypeError, ValueError):
            duree = 0
        duree = min(duree or 86400, 86400)  # la doc annonce 24 h ; on ne dépasse jamais
        cache.set(cle, j, max(duree - 60, 60))
        return j

    def entetes(self):
        numero = (self.c.reglage("numero_client") or "").strip()
        if not numero:
            raise ErreurConnecteur(_("Numéro de compte revendeur Ingram Micro absent (réglage du connecteur)."))
        return {
            "IM-CustomerNumber": numero,
            "IM-CountryCode": (self.c.reglage("pays") or "FR").upper(),
            "IM-CorrelationID": uuid.uuid4().hex,  # 32 caractères
            "IM-SenderID": self.c.reglage("expediteur") or "Zapram-PSA",
        }

    def appel(self, methode, chemin, **kwargs):
        """Appel authentifié. Un jeton refusé (révoqué, expiré plus tôt que prévu) est renouvelé une fois."""
        for essai in (1, 2):
            try:
                return self.c.requete(methode, self.url(chemin), jeton=self.jeton(renouveler=essai == 2),
                                      entetes=self.entetes(), **kwargs)
            except ErreurConnecteur as e:
                if essai == 1 and "(401)" in str(e):
                    continue
                raise

    # --- Catalogue ----------------------------------------------------------------------------
    def rechercher(self, mot_cle, page=1, par_page=25):
        """GET /resellers/v6/catalog : recherche par mot-clé ou référence. Renvoie (produits, total)."""
        r = self.appel("GET", "/resellers/v6/catalog", params={
            "keyword": mot_cle, "pageNumber": page, "pageSize": min(par_page, 100),
        })
        return [produit(p) for p in liste(r, "catalog")], int(val(r, "recordsFound", defaut=0) or 0)

    def detail(self, reference):
        """GET /resellers/v6/catalog/details/{ingramPartNumber}."""
        return self.appel("GET", f"/resellers/v6/catalog/details/{reference}")

    def prix_et_dispo(self, references):
        """POST /resellers/v6/catalog/priceandavailability, par lots de 50. Renvoie {référence: dict}."""
        resultat = {}
        refs = [r for r in dict.fromkeys(references) if r]
        for i in range(0, len(refs), MAX_PRIX_DISPO):
            lot = refs[i:i + MAX_PRIX_DISPO]
            r = self.appel("POST", "/resellers/v6/catalog/priceandavailability",
                           params={"includeAvailability": "true", "includePricing": "true"},
                           json_corps={"products": [{"ingramPartNumber": ref} for ref in lot]})
            for ligne in (r if isinstance(r, list) else liste(r, "products")):
                p = prix_dispo(ligne)
                if p["reference"]:
                    resultat[p["reference"]] = p
        return resultat

    # --- Commandes ----------------------------------------------------------------------------
    def commandes(self, page=1, par_page=100):
        """GET /resellers/v6/orders/search. Renvoie (commandes, page suivante ?)."""
        r = self.appel("GET", "/resellers/v6/orders/search", params={"pageNumber": page, "pageSize": par_page})
        lignes = liste(r, "orders")
        total = int(val(r, "recordsFound", defaut=0) or 0)
        suivante = bool(val(r, "nextPage")) or page * par_page < total
        return lignes, suivante and bool(lignes)

    def commande(self, numero):
        """GET /resellers/v6.1/orders/{ingramOrderNumber} : détail, lignes, expéditions et suivi."""
        return self.appel("GET", f"/resellers/v6.1/orders/{numero}")


# --- Mise en forme des réponses ---------------------------------------------------------------
def produit(p):
    return {
        "reference": val(p, "ingramPartNumber", defaut=""),
        "ref_fabricant": val(p, "vendorPartNumber", defaut=""),
        "fabricant": val(p, "vendorName", defaut=""),
        "description": val(p, "description", defaut=""),
        "complement": val(p, "extraDescription", defaut=""),
        "categorie": " › ".join(x for x in (val(p, "category"), val(p, "subCategory")) if x),
        "ean": val(p, "upcCode", "upc", defaut=""),
        "arrete": str(val(p, "discontinued", defaut="")).lower() == "true",
        "autorise": str(val(p, "authorizedToPurchase", defaut="true")).lower() != "false",
    }


def _nombre(v):
    try:
        return float(v)
    except (TypeError, ValueError):
        return None


def prix_dispo(ligne):
    prix = val(ligne, "pricing", defaut={}) or {}
    dispo = val(ligne, "availability", defaut={}) or {}
    entrepots = [{
        "lieu": val(e, "location", defaut=""),
        "quantite": int(_nombre(val(e, "quantityAvailable", defaut=0)) or 0),
        "commande": int(_nombre(val(e, "quantityOnOrder", defaut=0)) or 0),
        "arrivee": val(e, "quantityBackorderedEta", defaut=""),
    } for e in liste(dispo, "availabilityByWarehouse")]
    statut = str(val(ligne, "productStatusCode", defaut="")).upper()
    return {
        "reference": val(ligne, "ingramPartNumber", defaut=""),
        "prix_achat": _nombre(val(prix, "customerPrice")),
        "prix_public": _nombre(val(prix, "retailPrice")),
        "devise": val(prix, "currencyCode", defaut="EUR"),
        "disponible": bool(val(dispo, "available", defaut=False)),
        "stock": int(_nombre(val(dispo, "totalAvailability", defaut=0)) or 0),
        "entrepots": entrepots,
        # « E » = erreur côté Ingram (produit inconnu, non autorisé…), avec un message.
        "erreur": val(ligne, "productStatusMessage", defaut="") if statut == "E" else "",
    }


def jour(texte):
    """« 2026-11-21 » ou « 2026-11-21T09:30:00Z » → « 21/11/2026 » ; autre texte rendu tel quel."""
    m = re.match(r"(\d{4})-(\d{2})-(\d{2})", str(texte or ""))
    return f"{m[3]}/{m[2]}/{m[1]}" if m else (texte or "")


def suivis(detail):
    """Numéros de suivi d'une commande : lines[].shipmentDetails[].carrierDetails[].trackingDetails[]."""
    vus, resultat = set(), []
    for ligne in liste(detail, "lines"):
        for exp in liste(ligne, "shipmentDetails"):
            for transp in liste(exp, "carrierDetails"):
                for t in liste(transp, "trackingDetails"):
                    numero = val(t, "trackingNumber", defaut="")
                    if numero and numero not in vus:
                        vus.add(numero)
                        resultat.append({
                            "numero": numero,
                            "url": val(t, "trackingUrl", defaut=""),
                            "transporteur": val(transp, "carrierName", "carrierCode", defaut=""),
                            "expedie_le": jour(val(transp, "shippedDate", defaut="") or val(exp, "shippedDate", defaut="")),
                            "livre_le": jour(val(transp, "deliveredDate", defaut="")),
                        })
    return resultat


def lignes_commande(detail):
    return [{
        "reference": val(l, "ingramPartNumber", defaut=""),
        "ref_fabricant": val(l, "vendorPartNumber", defaut=""),
        "description": val(l, "partDescription", defaut=""),
        "quantite": int(_nombre(val(l, "quantityOrdered", defaut=0)) or 0),
        "confirmee": int(_nombre(val(l, "quantityConfirmed", defaut=0)) or 0),
        "prix_unitaire": _nombre(val(l, "unitPrice")),
        "montant": _nombre(val(l, "extendedPrice")),
        "statut": val(l, "lineStatus", defaut=""),
        "livraison_prevue": jour(val(l, "promisedDeliveryDate", defaut="")),
    } for l in liste(detail, "lines")]
