"""Connecteur Pax8 (place de marché cloud) : API partenaire v1, documentée sur devx.pax8.com.

- Authentification : OAuth 2 client_credentials, POST /v1/token (JSON), jeton d'accès de 24 h gardé en
  cache mémoire, jamais en base.
- Catalogue et prix : consultés en direct depuis /integrations/pax8/, pas de copie.
- Sociétés (clients finaux) : LienExterne(integration="pax8", genre="client"), à rattacher aux clients.
- Abonnements : recopiés dans AbonnementPax8, visibles sur la fiche du client rattaché.
Lecture seule : le PSA ne passe aucune commande chez Pax8.
"""
from datetime import date
from decimal import Decimal, InvalidOperation

from django.core.cache import cache
from django.utils import timezone

from integrations.base import Champ, Connecteur, ErreurConnecteur, Secret, Synchro
from integrations.registre import enregistrer
from django.utils.translation import gettext_lazy as _
from django.utils.translation import gettext_lazy

TAILLE_PAGE = 200
MAX_PAGES = 50
CLE_CACHE = "integrations:pax8:jeton_acces"
AUDIENCE = "https://api.pax8.com"


def _decimal(valeur):
    if valeur in (None, ""):
        return None
    try:
        return Decimal(str(valeur)).quantize(Decimal("0.01"))
    except (InvalidOperation, ValueError):
        return None


def _jour(valeur):
    try:
        return date.fromisoformat(str(valeur)[:10]) if valeur else None
    except ValueError:
        return None


@enregistrer
class Pax8(Connecteur):
    code = "pax8"
    nom = "Pax8"
    editeur = "Pax8"
    categorie = gettext_lazy("Grossistes")
    description = (_("Catalogue cloud et prix d'achat en direct (Microsoft 365, sécurité, sauvegarde…), "
                   "abonnements de chaque client sur sa fiche."))
    icone = "colis"
    site = "https://www.pax8.com"
    aide = (gettext_lazy("Dans l'application Pax8 : Integrations › Pax8 API (ou Paramètres › Developer), créez des identifiants "
            "d'API. Le Client ID se saisit ci-dessous ; le Client Secret va dans le coffre puis dans les secrets du serveur, "
            "jamais ici. Le PSA ne fait que lire : catalogue, prix, sociétés et abonnements. "
            "Rattachez ensuite chaque société Pax8 à son client dans l'écran « Sociétés »."))
    module = "produits"
    champs = (
        Champ("client_id", gettext_lazy("Client ID"), obligatoire=True),
        Champ("url_api", gettext_lazy("Adresse de l'API"), type="url", obligatoire=True, defaut="https://api.pax8.com/v1"),
        Champ("coefficient", gettext_lazy("Coefficient de revente"), type="nombre", defaut="1.2",
              aide=gettext_lazy("Sert seulement quand Pax8 ne donne pas de prix public conseillé : vente = achat × coefficient.")),
    )
    secrets = (Secret("secret", gettext_lazy("Client Secret")),)
    synchros = (
        Synchro("societes", gettext_lazy("Sociétés"), sens="entrant", intervalle=24 * 60,
                description=_("Sociétés (clients finaux) du compte Pax8, à rattacher aux clients du PSA.")),
        Synchro("abonnements", gettext_lazy("Abonnements"), sens="entrant", intervalle=6 * 60,
                description=_("Abonnements de chaque société : produit, quantité, coût, échéance.")),
    )
    urls = "integrations_pax8.urls"
    menu = ((gettext_lazy("Catalogue"), "pax8_catalogue"), (gettext_lazy("Abonnements"), "pax8_abonnements"), (gettext_lazy("Sociétés"), "pax8_societes"))
    panneau_client = "integrations_pax8/panneau.html"

    # --- Accès à l'API ---------------------------------------------------------------------------
    def _base(self):
        return str(self.reglage("url_api") or "").rstrip("/")

    def jeton_acces(self, renouveler=False):
        if not renouveler:
            jeton = cache.get(CLE_CACHE)
            if jeton:
                return jeton
        reponse = self.requete("POST", self._base() + "/token", json_corps={
            "client_id": self.reglage("client_id"), "client_secret": self.secret("secret"),
            "audience": AUDIENCE, "grant_type": "client_credentials"})
        jeton = reponse.get("access_token")
        if not jeton:
            raise ErreurConnecteur(_("Pax8 n'a pas renvoyé de jeton d'accès : identifiants d'API à vérifier."))
        try:
            duree = int(reponse.get("expires_in") or 3600)
        except (TypeError, ValueError):
            duree = 3600
        cache.set(CLE_CACHE, jeton, max(60, duree - 300))
        return jeton

    def appel(self, chemin, params=None):
        """GET authentifié. Un 401 (jeton expiré) déclenche un seul renouvellement."""
        url = self._base() + chemin
        try:
            return self.requete("GET", url, jeton=self.jeton_acces(), params=params)
        except ErreurConnecteur as e:
            if "(401)" not in str(e):
                raise
            cache.delete(CLE_CACHE)
            return self.requete("GET", url, jeton=self.jeton_acces(renouveler=True), params=params)

    def pages(self, chemin, params=None):
        """Parcourt une liste paginée ({"content": [...], "page": {"totalPages": n, "number": i}})."""
        for numero in range(MAX_PAGES):
            reponse = self.appel(chemin, {**(params or {}), "page": numero, "size": TAILLE_PAGE})
            elements = reponse.get("content") or []
            yield from elements
            total = (reponse.get("page") or {}).get("totalPages")
            if not elements or (total is not None and numero + 1 >= int(total)) or \
                    (total is None and len(elements) < TAILLE_PAGE):
                return

    # --- Catalogue en direct ---------------------------------------------------------------------
    def coefficient(self):
        try:
            c = Decimal(str(self.reglage("coefficient") or "1").replace(",", "."))
        except InvalidOperation:
            return Decimal("1")
        return c if c > 0 else Decimal("1")

    def rechercher(self, texte="", page=1, taille=25):
        """Une page du catalogue. Renvoie (produits, pagination Pax8)."""
        params = {"page": max(page - 1, 0), "size": taille, "sort": "name,asc"}
        if texte:
            params["search"] = texte
        reponse = self.appel("/products", params)
        produits = [{"id": p.get("id") or "", "nom": p.get("name") or "", "editeur": p.get("vendorName") or "",
                     "reference": p.get("sku") or p.get("vendorSku") or "",
                     "description": p.get("shortDescription") or "",
                     "engagement": bool(p.get("requiresCommitment"))} for p in reponse.get("content") or []]
        return produits, reponse.get("page") or {}

    def prix(self, produit_id):
        """Grille de prix d'un produit : une ligne par durée de facturation et tranche de quantité."""
        from .models import AbonnementPax8
        coef = self.coefficient()
        lignes = []
        for p in (self.appel(f"/products/{produit_id}/pricing").get("content") or []):
            for r in p.get("rates") or []:
                achat = _decimal(r.get("partnerBuyRate"))
                public = _decimal(r.get("suggestedRetailPrice"))
                lignes.append({
                    "terme": AbonnementPax8.TERMES.get(p.get("billingTerm"), p.get("billingTerm") or ""),
                    "engagement": p.get("commitmentTerm") or "", "unite": p.get("unitOfMeasurement") or "",
                    "de": r.get("startQuantityRange"), "a": r.get("endQuantityRange"),
                    "achat": achat, "public": public,
                    "vente": public if public is not None else (
                        (achat * coef).quantize(Decimal("0.01")) if achat is not None else None)})
        return lignes

    # --- Contrat du socle ------------------------------------------------------------------------
    def tester_connexion(self):
        self.jeton_acces(renouveler=True)
        reponse = self.appel("/companies", {"page": 0, "size": 1})
        total = (reponse.get("page") or {}).get("totalElements")
        return _("Connecté à Pax8") + ((_(" (%(total)s société(s)).") % {"total": total}) if total is not None else ".")

    def synchroniser(self, action, journal):
        if action == "societes":
            return self._synchro_societes(journal)
        if action == "abonnements":
            return self._synchro_abonnements(journal)
        raise ErreurConnecteur((_("Synchronisation inconnue : %(action)s.") % {"action": action}))

    def _liens(self):
        from integrations.models import LienExterne
        return LienExterne.objects.filter(integration=self.code, genre="client")

    def _synchro_societes(self, journal):
        from integrations_datto.synchro import client_par_code
        maintenant = timezone.now()
        for brut in self.pages("/companies"):
            ident = str(brut.get("id") or "")
            if not ident:
                journal.ignore()
                continue
            libelle = str(brut.get("name") or ident)[:255]
            adresse = brut.get("address") or {}
            donnees = {"ville": adresse.get("city") or "", "statut": brut.get("status") or "",
                       "reference": brut.get("externalId") or ""}
            lien, cree = self._liens().get_or_create(
                integration=self.code, genre="client", id_externe=ident,
                defaults={"libelle": libelle, "donnees": donnees, "vu_le": maintenant})
            if not lien.client_id and not (lien.donnees or {}).get("manuel"):
                # Le code client du PSA (CUAAMM-XXXX) mis en « External ID » ou dans le nom chez Pax8.
                trouve = client_par_code(brut.get("externalId"), libelle)
                if trouve:
                    lien.client = trouve
                    journal.note(f"Société « {libelle} » rattachée à {trouve.code_client} par son code client.")
            lien.libelle, lien.vu_le = libelle, maintenant
            lien.donnees = {**(lien.donnees or {}), **donnees}
            lien.save()
            journal.cree() if cree else journal.maj()

    def _synchro_abonnements(self, journal):
        from .models import AbonnementPax8
        rattachements = dict(self._liens().filter(client__isnull=False).values_list("id_externe", "client_id"))
        noms = {}
        vus = set()
        for brut in self.pages("/subscriptions"):
            ident = str(brut.get("id") or "")
            if not ident:
                journal.ignore()
                continue
            vus.add(ident)
            societe = str(brut.get("companyId") or "")
            produit_id = str(brut.get("productId") or "")
            nom = brut.get("productName") or noms.get(produit_id)
            if not nom and produit_id:
                try:
                    nom = self.appel(f"/products/{produit_id}").get("name") or ""
                except ErreurConnecteur:
                    nom = ""
                noms[produit_id] = nom
            _, cree = AbonnementPax8.objects.update_or_create(id_externe=ident, defaults={
                "societe_externe": societe, "client_id": rattachements.get(societe),
                "produit_id": produit_id, "produit": (nom or produit_id)[:255],
                "quantite": _decimal(brut.get("quantity")) or 0, "statut": str(brut.get("status") or "")[:30],
                "terme": str(brut.get("billingTerm") or "")[:20],
                "prix": _decimal(brut.get("price")), "cout": _decimal(brut.get("partnerCost")),
                "devise": str(brut.get("currencyCode") or "EUR")[:3],
                "debut": _jour(brut.get("startDate")), "fin": _jour(brut.get("endDate")),
                "fin_engagement": _jour((brut.get("commitmentTerm") or {}).get("endDate")),
            })
            journal.cree() if cree else journal.maj()
        n = AbonnementPax8.objects.exclude(id_externe__in=vus).delete()[0]
        if n:
            journal.note(f"{n} abonnement(s) disparu(s) de Pax8 retiré(s).")

    def contexte_client(self, client, request):
        if not self._liens().filter(client=client).exists():
            return None
        abonnements = [a for a in client.abonnements_pax8.all() if a.actif]
        totaux = [a.cout_total for a in abonnements if a.cout_total is not None and a.terme == "Monthly"]
        return {"abonnements": abonnements, "mensuel": sum(totaux) if totaux else None}
