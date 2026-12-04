"""Client de l'API publique Pennylane v2 (https://pennylane.readme.io).

- Adresse : https://app.pennylane.com/api/external/v2 (réglage « Adresse de l'API » du connecteur).
- Jeton d'entreprise « Read and write » (Paramètres › Connectivité › Développeurs › Générer un jeton),
  envoyé en « Authorization: Bearer ». Il vient de INTEGRATION_PENNYLANE_JETON (secret du serveur),
  dont la valeur de référence vit dans le coffre de l'exploitant. Jamais en base ni dans un journal.
- Pagination par curseur ({items, has_more, next_cursor}), filtres en JSON dans le paramètre « filter ».
- Limite : 25 requêtes toutes les 5 secondes par jeton ; une réponse 429 donne « retry-after ».
"""
import json
import time
import urllib.error
import urllib.parse
import urllib.request

from integrations.base import ErreurConnecteur
from django.utils.translation import gettext as _, gettext_lazy

URL_DEFAUT = "https://app.pennylane.com/api/external/v2"
LIMITE_PAGE = 100
ESSAIS_429 = 3


class ErreurPennylane(ErreurConnecteur):
    """Appel refusé ou impossible ; le message est lisible par l'équipe (jamais le jeton)."""

    def __init__(self, message, statut=None, details=None):
        super().__init__(message)
        self.statut = statut
        self.details = details or {}


TEXTES = {
    400: gettext_lazy("Pennylane a refusé la demande"),
    401: gettext_lazy("Jeton Pennylane refusé (expiré ou révoqué) : en générer un nouveau"),
    403: gettext_lazy("Le jeton Pennylane n'a pas les droits nécessaires (choisir « Read and write » pour l'API V2)"),
    404: gettext_lazy("Élément introuvable dans Pennylane"),
    409: gettext_lazy("Pennylane a déjà un élément avec cette référence"),
    422: gettext_lazy("Pennylane a refusé les données"),
}


def _message_erreur(statut, corps):
    try:
        donnees = json.loads(corps or b"{}")
    except ValueError:
        donnees = {}
    if not isinstance(donnees, dict):
        donnees = {}
    detail = donnees.get("message") or donnees.get("error") or donnees.get("errors") or ""
    if isinstance(detail, (list, dict)):
        detail = json.dumps(detail, ensure_ascii=False)
    base = TEXTES.get(statut, f"Pennylane a répondu {statut}")
    return (f"{base} : {str(detail)[:300]}" if detail else f"{base}."), donnees


def _ouvrir(requete, timeout):
    """Point d'entrée réseau unique (remplacé dans les tests)."""
    return urllib.request.urlopen(requete, timeout=timeout)


def _attendre(secondes):
    time.sleep(secondes)


def filtre(*conditions):
    """filtre(("external_reference", "eq", "CU2701-0001"), …) → valeur du paramètre « filter »."""
    return json.dumps([{"field": c, "operator": o, "value": v} for c, o, v in conditions])


class Api:
    def __init__(self, jeton, url=URL_DEFAUT):
        if not jeton:
            raise ErreurPennylane(_("Jeton Pennylane absent."))
        self.jeton = jeton
        self.url = (url or URL_DEFAUT).rstrip("/")

    def appel(self, methode, chemin, params=None, corps=None, timeout=20):
        """Un appel à l'API. Renvoie le JSON décodé (ou {} si la réponse est vide)."""
        url = f"{self.url}/{chemin.lstrip('/')}"
        if params:
            url += "?" + urllib.parse.urlencode(params)
        donnees = json.dumps(corps).encode() if corps is not None else None
        entetes = {"Authorization": f"Bearer {self.jeton}", "Accept": "application/json",
                   "User-Agent": "Zapram-PSA"}
        if donnees is not None:
            entetes["Content-Type"] = "application/json"
        for essai in range(ESSAIS_429 + 1):
            requete = urllib.request.Request(url, data=donnees, method=methode, headers=entetes)
            try:
                with _ouvrir(requete, timeout) as reponse:
                    brut = reponse.read()
            except urllib.error.HTTPError as e:
                corps_erreur = e.read() if e.fp else b""
                if e.code == 429 and essai < ESSAIS_429:
                    attente = (e.headers.get("retry-after") if e.headers else None) or 5
                    try:
                        _attendre(min(float(attente), 30))
                    except ValueError:
                        _attendre(5)
                    continue
                if e.code == 429:
                    raise ErreurPennylane(_("Pennylane limite les appels (25 toutes les 5 secondes) : "
                                          "réessayer dans une minute."), statut=429) from None
                message, details = _message_erreur(e.code, corps_erreur)
                raise ErreurPennylane(message, statut=e.code, details=details) from None
            except (urllib.error.URLError, TimeoutError, OSError) as e:
                raise ErreurPennylane((_("Pennylane ne répond pas (%(erreur)s).") % {"erreur": getattr(e, 'reason', e)})) from None
            if not brut:
                return {}
            try:
                return json.loads(brut)
            except ValueError:
                raise ErreurPennylane(_("Pennylane a renvoyé une réponse illisible (pas du JSON).")) from None

    def parcourir(self, chemin, filtres=None, limite=None):
        """Tous les éléments d'une liste, page après page."""
        limite = limite or LIMITE_PAGE
        curseur = ""
        while True:
            params = {"limit": limite}
            if curseur:
                params["cursor"] = curseur
            if filtres:
                params["filter"] = filtres
            page = self.appel("GET", chemin, params=params)
            yield from page.get("items") or []
            curseur = page.get("next_cursor")
            if not page.get("has_more") or not curseur:
                return

    def premier(self, chemin, filtres):
        for element in self.parcourir(chemin, filtres=filtres, limite=1):
            return element
        return None

    # --- Raccourcis -----------------------------------------------------------------------------
    def moi(self):
        return self.appel("GET", "me")

    def clients(self):
        return self.parcourir("customers")

    def client_par_reference(self, reference):
        return self.premier("customers", filtre(("external_reference", "eq", reference)))

    def client_par_siren(self, siren):
        return self.premier("customers", filtre(("reg_no", "eq", siren)))

    @staticmethod
    def _chemin_client(type_client):
        return "individual_customers" if type_client == "individual" else "company_customers"

    def creer_client(self, type_client, corps):
        return self.appel("POST", self._chemin_client(type_client), corps=corps)

    def modifier_client(self, type_client, pennylane_id, corps):
        return self.appel("PUT", f"{self._chemin_client(type_client)}/{int(pennylane_id)}", corps=corps)

    def devis(self):
        return self.parcourir("quotes")

    def un_devis(self, pennylane_id):
        return self.appel("GET", f"quotes/{int(pennylane_id)}")

    def creer_devis(self, corps):
        return self.appel("POST", "quotes", corps=corps)

    def factures(self):
        return self.parcourir("customer_invoices")

    def une_facture(self, pennylane_id):
        return self.appel("GET", f"customer_invoices/{int(pennylane_id)}")

    def facture_par_reference(self, reference):
        return self.premier("customer_invoices", filtre(("external_reference", "eq", reference)))

    def creer_facture(self, corps):
        """Facture, brouillon (draft=True) ou finalisée, ou avoir (montants négatifs, credited_invoice_id)."""
        return self.appel("POST", "customer_invoices", corps=corps)

    def finaliser_facture(self, pennylane_id):
        """Brouillon → facture finalisée et numérotée (ne se modifie plus ensuite)."""
        return self.appel("PUT", f"customer_invoices/{int(pennylane_id)}/finalize")

    # --- Finance (option « pennylane » de PSA_OPTIONS) -----------------------------------------
    # Portées du jeton : bank_accounts, transactions, suppliers, supplier_invoices, customer_mandates,
    # exports:fec (lecture seule suffit, sauf customer_mandates:all pour demander un mandat GoCardless).
    def comptes_bancaires(self):
        return self.parcourir("bank_accounts")

    def transactions(self, depuis=None):
        """Transactions bancaires comptabilisées, éventuellement depuis une date (incluse)."""
        filtres = filtre(("date", "gteq", depuis.isoformat())) if depuis else None
        return self.parcourir("transactions", filtres=filtres)

    def fournisseurs(self):
        return self.parcourir("suppliers")

    def factures_fournisseurs(self, depuis=None):
        filtres = filtre(("date", "gteq", depuis.isoformat())) if depuis else None
        return self.parcourir("supplier_invoices", filtres=filtres)

    def une_facture_fournisseur(self, pennylane_id):
        return self.appel("GET", f"supplier_invoices/{int(pennylane_id)}")

    def mandats_sepa(self):
        return self.parcourir("sepa_mandates")

    def mandats_gocardless(self):
        return self.parcourir("gocardless_mandates")

    def demander_mandat_gocardless(self, client_id, destinataires, objet=None, texte=None):
        """Pennylane envoie au client l'e-mail de mise en place du prélèvement GoCardless (réponse 204)."""
        return self.appel("POST", "gocardless_mandates/mail_requests", corps={
            "customer_id": int(client_id),
            "email": {"subject": objet, "body": texte, "recipients": list(destinataires)}})

    def demander_fec(self, debut, fin):
        return self.appel("POST", "exports/fecs", corps={"period_start": debut.isoformat(),
                                                         "period_end": fin.isoformat()})

    def export_fec(self, pennylane_id):
        """État de l'export ; « file_url » (valable 30 minutes) quand il est prêt."""
        return self.appel("GET", f"exports/fecs/{int(pennylane_id)}")
