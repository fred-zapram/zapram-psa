"""Connecteur TD SYNNEX : API revendeur StreamOne Ion (v3).

- Authentification : OAuth 2, jeton de rafraîchissement (« refresh token ») délivré dans le portail
  StreamOne Ion, échangé contre un jeton d'accès de courte durée (POST /oauth/token,
  grant_type=refresh_token). Le jeton d'accès est gardé en cache mémoire, jamais en base.
- Catalogue (produits, prix) : consulté en direct depuis l'écran /integrations/tdsynnex/, pas de copie.
- Commandes et suivi : recopiés dans CommandeTDSynnex par la synchro « commandes ».
- Clients finaux du compte Ion : LienExterne(integration="tdsynnex", genre="client"), à rattacher
  à un client du PSA ; leurs commandes apparaissent alors sur la fiche client.

Chemins de l'API regroupés dans CHEMINS : à ajuster ici seulement si la documentation de votre compte
diffère (docs.streamone.cloud).
"""
from decimal import Decimal, InvalidOperation

from django.core.cache import cache
from django.utils import timezone
from django.utils.dateparse import parse_datetime

from integrations.base import Champ, Connecteur, ErreurConnecteur, Secret, Synchro
from integrations.registre import enregistrer
from django.utils.translation import gettext_lazy as _
from django.utils.translation import gettext_lazy

CHEMINS = {
    "jeton": "/oauth/token",
    "produits": "/api/v3/accounts/{compte}/products",
    "produit": "/api/v3/accounts/{compte}/products/{id}",
    "commandes": "/api/v3/accounts/{compte}/orders",
    "commande": "/api/v3/accounts/{compte}/orders/{id}",
    "clients": "/api/v3/accounts/{compte}/customers",
}
TAILLE_PAGE = 50
MAX_PAGES = 40  # garde-fou : 2 000 objets par synchro au plus
CLE_CACHE = "integrations:tdsynnex:jeton_acces"


def _decimal(valeur):
    if valeur in (None, ""):
        return None
    try:
        return Decimal(str(valeur)).quantize(Decimal("0.01"))
    except (InvalidOperation, ValueError):
        return None


def _date(valeur):
    if not valeur:
        return None
    d = parse_datetime(str(valeur))
    if d and timezone.is_naive(d):
        d = timezone.make_aware(d, timezone.utc)
    return d


def _premier(objet, *cles, defaut=""):
    """Première valeur non vide parmi plusieurs noms de champ (l'API varie selon les versions)."""
    for cle in cles:
        valeur = objet.get(cle)
        if valeur not in (None, ""):
            return valeur
    return defaut


@enregistrer
class TDSynnex(Connecteur):
    code = "tdsynnex"
    nom = gettext_lazy("TD SYNNEX")
    editeur = gettext_lazy("TD SYNNEX (StreamOne Ion)")
    categorie = gettext_lazy("Grossistes")
    description = (_("Catalogue et prix d'achat en direct, commandes et leur suivi, clients finaux rattachés "
                   "aux fiches clients."))
    icone = "colis"
    site = "https://www.tdsynnex.com/ion/"
    aide = (gettext_lazy("Ouvrez le portail StreamOne Ion (compte revendeur TD SYNNEX France), menu Paramètres › API : "
            "notez le numéro de compte (accountId) et générez un jeton de rafraîchissement. Le numéro va "
            "ci-dessous ; le jeton va dans votre coffre à secrets puis dans "
            "la variable d'environnement secrète INTEGRATION_TDSYNNEX_JETON, avant redémarrage du PSA."))
    module = "produits"
    champs = (
        Champ("compte", gettext_lazy("Numéro de compte StreamOne Ion"), obligatoire=True,
              aide=gettext_lazy("accountId, visible dans le portail StreamOne Ion.")),
        Champ("url_api", gettext_lazy("Adresse de l'API"), type="url", obligatoire=True, defaut="https://ion.tdsynnex.com"),
        Champ("coefficient", gettext_lazy("Coefficient de revente"), type="nombre", defaut="1.25",
              aide=gettext_lazy("Prix de vente conseillé = prix d'achat × coefficient (1,25 = marge de 25 %).")),
    )
    secrets = (Secret("jeton", gettext_lazy("Jeton de rafraîchissement StreamOne Ion")),)
    synchros = (
        Synchro("commandes", gettext_lazy("Commandes et suivi"), sens="entrant", intervalle=60,
                description=_("Recopie les commandes du compte et met à jour leur statut.")),
        Synchro("clients", gettext_lazy("Clients finaux"), sens="entrant", intervalle=24 * 60,
                description=_("Liste les clients finaux du compte Ion, à rattacher aux clients du PSA.")),
    )
    urls = "integrations_tdsynnex.urls"
    menu = ((gettext_lazy("Catalogue"), "tdsynnex_catalogue"), (gettext_lazy("Commandes"), "tdsynnex_commandes"),
            (gettext_lazy("Clients finaux"), "tdsynnex_clients"))
    panneau_client = "integrations_tdsynnex/panneau.html"

    # --- Accès à l'API ---------------------------------------------------------------------------
    def _base(self):
        return str(self.reglage("url_api") or "").rstrip("/")

    def _chemin(self, nom, **valeurs):
        compte = str(self.reglage("compte") or "").strip()
        if not compte:
            raise ErreurConnecteur(_("Numéro de compte StreamOne Ion absent : à saisir dans la configuration."))
        return self._base() + CHEMINS[nom].format(compte=compte, **valeurs)

    def jeton_acces(self, renouveler=False):
        """Jeton d'accès (Bearer), obtenu à partir du jeton de rafraîchissement et gardé en cache."""
        if not renouveler:
            jeton = cache.get(CLE_CACHE)
            if jeton:
                return jeton
        reponse = self.requete("POST", self._base() + CHEMINS["jeton"],
                               donnees={"grant_type": "refresh_token", "refresh_token": self.secret("jeton")})
        jeton = reponse.get("access_token")
        if not jeton:
            raise ErreurConnecteur(_("TD SYNNEX n'a pas renvoyé de jeton d'accès : jeton de rafraîchissement à vérifier."))
        try:
            duree = int(reponse.get("expires_in") or 3600)
        except (TypeError, ValueError):
            duree = 3600
        cache.set(CLE_CACHE, jeton, max(60, duree - 120))
        return jeton

    def appel(self, methode, nom, *, params=None, json_corps=None, **valeurs):
        """Appel authentifié. Un 401 (jeton d'accès expiré) déclenche un seul renouvellement."""
        url = self._chemin(nom, **valeurs)
        try:
            return self.requete(methode, url, jeton=self.jeton_acces(), params=params, json_corps=json_corps)
        except ErreurConnecteur as e:
            if "(401)" not in str(e):
                raise
            cache.delete(CLE_CACHE)
            return self.requete(methode, url, jeton=self.jeton_acces(renouveler=True), params=params,
                                json_corps=json_corps)

    def pages(self, nom, params=None):
        """Parcourt une liste paginée ({"data": [...], "pagination": {...}})."""
        page = 1
        while page <= MAX_PAGES:
            reponse = self.appel("GET", nom, params={**(params or {}), "page": page, "pageSize": TAILLE_PAGE})
            elements = reponse.get("data") or []
            yield from elements
            pagination = reponse.get("pagination") or {}
            total_pages = pagination.get("totalPages")
            if not elements or (total_pages is not None and page >= int(total_pages)) or \
                    (total_pages is None and len(elements) < TAILLE_PAGE):
                return
            page += 1

    # --- Catalogue en direct ---------------------------------------------------------------------
    def coefficient(self):
        try:
            c = Decimal(str(self.reglage("coefficient") or "1").replace(",", "."))
        except InvalidOperation:
            return Decimal("1")
        return c if c > 0 else Decimal("1")

    def produit(self, brut):
        """Produit Ion → dict d'affichage, avec prix de vente conseillé."""
        achat = _decimal(_premier(brut, "price", "unitPrice", "cost", defaut=None))
        coef = self.coefficient()
        return {
            "id": str(_premier(brut, "id", "productId")),
            "nom": _premier(brut, "name", "displayName", "productName"),
            "reference": _premier(brut, "sku", "manufacturerPartNumber", "mpn", "id"),
            "description": _premier(brut, "description"),
            "editeur": _premier(brut, "vendorName", "vendor", "manufacturer"),
            "categorie": _premier(brut, "category", "vertical"),
            "facturation": {"Monthly": "Mensuel", "Annual": "Annuel", "One-Time": "Unique"}.get(
                brut.get("billingPeriod"), brut.get("billingPeriod") or ""),
            "achat": achat,
            "vente": (achat * coef).quantize(Decimal("0.01")) if achat is not None else None,
            "devise": _premier(brut, "currency", defaut="EUR"),
            "stock": _premier(brut, "availability", "stock", "quantityAvailable", defaut=None),
        }

    def rechercher(self, texte="", page=1, editeur="", categorie=""):
        """Une page du catalogue, filtrée côté TD SYNNEX. Renvoie (produits, pagination)."""
        params = {"page": page, "pageSize": TAILLE_PAGE}
        if texte:
            params["search"] = texte
        if editeur:
            params["vendorId"] = editeur
        if categorie:
            params["category"] = categorie
        reponse = self.appel("GET", "produits", params=params)
        produits = [self.produit(p) for p in reponse.get("data") or []]
        if texte:  # filtre local en plus, si l'API ignore le paramètre de recherche
            t = texte.lower()
            produits = [p for p in produits if t in " ".join(
                str(p[k]) for k in ("nom", "reference", "editeur", "description")).lower()] or produits
        return produits, reponse.get("pagination") or {}

    # --- Contrat du socle ------------------------------------------------------------------------
    def tester_connexion(self):
        self.jeton_acces(renouveler=True)
        reponse = self.appel("GET", "produits", params={"page": 1, "pageSize": 1})
        total = (reponse.get("pagination") or {}).get("totalRecords")
        compte = self.reglage("compte")
        if total is not None:
            return (_("Connecté au compte StreamOne Ion %(compte)s (%(total)s produits au catalogue).") % {"compte": compte, "total": total})
        return (_("Connecté au compte StreamOne Ion %(compte)s.") % {"compte": compte})

    def synchroniser(self, action, journal):
        if action == "commandes":
            return self._synchro_commandes(journal)
        if action == "clients":
            return self._synchro_clients(journal)
        raise ErreurConnecteur((_("Synchronisation inconnue : %(action)s.") % {"action": action}))

    def _synchro_clients(self, journal):
        from integrations.models import LienExterne
        maintenant = timezone.now()
        for brut in self.pages("clients"):
            ident = str(_premier(brut, "id", "customerId"))
            if not ident:
                journal.erreur("Client final sans identifiant ignoré.")
                continue
            libelle = str(_premier(brut, "name", "customerName", "companyName", defaut=ident))[:255]
            donnees = {cle: _premier(brut, *noms) for cle, noms in (
                ("email", ("email", "customerEmail")), ("pays", ("country",)), ("ville", ("city",)),
                ("tva", ("vatId", "vatNumber"))) if _premier(brut, *noms)}
            lien, cree = LienExterne.objects.get_or_create(
                integration=self.code, genre="client", id_externe=ident,
                defaults={"libelle": libelle, "donnees": donnees, "vu_le": maintenant})
            if cree:
                journal.cree()
            elif lien.libelle != libelle or lien.donnees != donnees:
                lien.libelle, lien.donnees, lien.vu_le = libelle, donnees, maintenant
                lien.save(update_fields=["libelle", "donnees", "vu_le", "modifie_le"])
                journal.maj()
            else:
                LienExterne.objects.filter(pk=lien.pk).update(vu_le=maintenant)
                journal.ignore()

    def _synchro_commandes(self, journal):
        from integrations.models import LienExterne

        from .models import CommandeTDSynnex
        rattachements = dict(LienExterne.objects.filter(integration=self.code, genre="client", client__isnull=False)
                             .values_list("id_externe", "client_id"))
        for brut in self.pages("commandes"):
            ident = str(_premier(brut, "id", "orderId"))
            if not ident:
                journal.erreur("Commande sans numéro ignorée.")
                continue
            client_externe = str(_premier(brut, "customerId"))
            distant = str(_premier(brut, "status"))
            valeurs = {
                "client_externe": client_externe,
                "client_id": rattachements.get(client_externe),
                "statut": CommandeTDSynnex.statut_de(distant),
                "statut_distant": distant[:50],
                "total": _decimal(_premier(brut, "total", "totalPrice", defaut=None)),
                "devise": str(_premier(brut, "currency", defaut="EUR"))[:3],
                "lignes": [{
                    "produit": str(_premier(l, "productId")),
                    "libelle": str(_premier(l, "productName", "name")),
                    "quantite": l.get("quantity") or 0,
                    "prix_unitaire": str(_decimal(l.get("unitPrice")) or ""),
                    "total": str(_decimal(l.get("totalPrice")) or ""),
                } for l in brut.get("items") or []],
                "note": str(_premier(brut, "notes")),
                "passee_le": _date(_premier(brut, "createdAt", "orderDate", defaut=None)),
                "maj_distante_le": _date(_premier(brut, "updatedAt", defaut=None)),
            }
            commande = CommandeTDSynnex.objects.filter(id_externe=ident).first()
            if commande is None:
                CommandeTDSynnex.objects.create(id_externe=ident, **valeurs)
                journal.cree()
                continue
            change = any(getattr(commande, k) != v for k, v in valeurs.items())
            if change:
                for k, v in valeurs.items():
                    setattr(commande, k, v)
                commande.save()
                journal.maj()
            else:
                journal.ignore()

    def contexte_client(self, client, request):
        from integrations.models import LienExterne

        from .models import CommandeTDSynnex
        comptes = LienExterne.objects.filter(integration=self.code, genre="client", client=client)
        if not comptes.exists():
            return None
        commandes = CommandeTDSynnex.objects.filter(client=client)
        return {"comptes": comptes, "noms_comptes": ", ".join(l.libelle for l in comptes), "commandes": commandes[:5], "nb_commandes": commandes.count()}
