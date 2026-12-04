"""Connecteur Infomaniak : API publique (api.infomaniak.com), jeton d'API du Manager, lecture seule.

- Produits : GET /1/products, recopiés dans ProduitInfomaniak (domaines, hébergements, messageries,
  kSuite… avec leur échéance).
- Comptes (organisations) : un LienExterne(integration="infomaniak", genre="compte") par compte vu sur
  les produits, à rattacher aux clients du PSA.

L'API n'a rien de propre au programme partenaire : le jeton montre ce que l'utilisateur voit dans le
Manager. Ce connecteur a été écrit sur la documentation publique, sans compte réel : si les produits
des clients gérés en tant que partenaire n'apparaissent pas, c'est à ajuster après un premier essai.
"""
from datetime import UTC, date, datetime

from django.utils import timezone

from integrations.base import Champ, Connecteur, ErreurConnecteur, Secret, Synchro
from integrations.registre import enregistrer
from django.utils.translation import gettext_lazy as _
from django.utils.translation import gettext_lazy

TAILLE_PAGE = 200
MAX_PAGES = 50


def _jour(valeur):
    """Les dates d'Infomaniak arrivent en secondes depuis 1970, parfois en texte ISO."""
    if valeur in (None, "", 0, "0"):
        return None
    try:
        return datetime.fromtimestamp(int(valeur), tz=UTC).date()
    except (TypeError, ValueError, OverflowError, OSError):
        pass
    try:
        return date.fromisoformat(str(valeur)[:10])
    except ValueError:
        return None


@enregistrer
class Infomaniak(Connecteur):
    code = "infomaniak"
    nom = "Infomaniak"
    editeur = "Infomaniak"
    categorie = gettext_lazy("Hébergement")
    description = (_("Domaines, hébergements, messageries et kSuite gérés chez Infomaniak, avec leurs échéances, "
                   "sur la fiche de chaque client."))
    icone = "nuage"
    site = "https://www.infomaniak.com"
    aide = (gettext_lazy("Dans le Manager Infomaniak : menu du profil › Développeur › Jetons API, créez un jeton (les droits de "
            "lecture suffisent). Il va dans le coffre puis dans les secrets du serveur, jamais ici. Le PSA ne fait que lire. "
            "Rattachez ensuite chaque compte Infomaniak à son client dans l'écran « Comptes ». "
            "Les produits des clients qui vous ont délégué leur gestion (programme partenaire) devraient "
            "apparaître avec leur propre compte : c'est à vérifier à la première synchronisation."))
    module = "support"
    champs = (Champ("url_api", gettext_lazy("Adresse de l'API"), type="url", obligatoire=True, defaut="https://api.infomaniak.com"),)
    secrets = (Secret("jeton", gettext_lazy("Jeton d'API")),)
    synchros = (
        Synchro("produits", gettext_lazy("Produits"), sens="entrant", intervalle=24 * 60,
                description=_("Produits visibles avec le jeton, et les comptes Infomaniak qui les portent.")),
    )
    urls = "integrations_infomaniak.urls"
    menu = ((gettext_lazy("Produits"), "infomaniak_produits"), (gettext_lazy("Comptes"), "infomaniak_comptes"))
    panneau_client = "integrations_infomaniak/panneau.html"

    # --- Accès à l'API ---------------------------------------------------------------------------
    def appel(self, chemin, params=None):
        reponse = self.requete("GET", str(self.reglage("url_api") or "").rstrip("/") + chemin,
                               jeton=self.secret("jeton"), params=params)
        if isinstance(reponse, dict) and reponse.get("result") == "error":
            erreur = reponse.get("error") or {}
            raise ErreurConnecteur((_("Infomaniak a refusé : %(valeur)s.") % {"valeur": erreur.get('description') or erreur.get('code') or '?'}))
        return reponse

    def pages(self, chemin):
        """Parcourt une liste paginée ({"data": [...], "page": i, "pages": n})."""
        for numero in range(1, MAX_PAGES + 1):
            reponse = self.appel(chemin, {"page": numero, "per_page": TAILLE_PAGE})
            elements = reponse.get("data") or []
            if not isinstance(elements, list):
                raise ErreurConnecteur(_("Infomaniak a renvoyé une liste de forme inattendue."))
            yield from elements
            try:
                total = int(reponse.get("pages") or 1)
            except (TypeError, ValueError):
                total = 1
            if not elements or numero >= total:
                return

    def noms_des_comptes(self):
        """{identifiant: nom} des comptes visibles. Facultatif : sans ce droit, les comptes gardent leur numéro."""
        try:
            return {str(c.get("id")): str(c.get("name") or "") for c in self.pages("/1/accounts") if c.get("id")}
        except ErreurConnecteur:
            return {}

    # --- Contrat du socle ------------------------------------------------------------------------
    def tester_connexion(self):
        reponse = self.appel("/1/products", {"page": 1, "per_page": 1})
        total = reponse.get("total")
        return _("Connecté à Infomaniak") + ((_(" (%(total)s produit(s) visibles).") % {"total": total}) if total is not None else ".")

    def _liens(self):
        from integrations.models import LienExterne
        return LienExterne.objects.filter(integration=self.code, genre="compte")

    def synchroniser(self, action, journal):
        if action != "produits":
            raise ErreurConnecteur((_("Synchronisation inconnue : %(action)s.") % {"action": action}))
        from integrations_datto.synchro import client_par_code

        from .models import ProduitInfomaniak
        maintenant = timezone.now()
        noms = self.noms_des_comptes()
        liens, vus = {}, set()
        for brut in self.pages("/1/products"):
            ident = str(brut.get("id") or "")
            if not ident:
                journal.ignore()
                continue
            vus.add(ident)
            compte = str(brut.get("account_id") or "")
            if compte and compte not in liens:
                libelle = (noms.get(compte) or f"Compte {compte}")[:255]
                lien, _x = self._liens().get_or_create(integration=self.code, genre="compte", id_externe=compte,
                                                      defaults={"libelle": libelle, "vu_le": maintenant})
                if not lien.client_id and not (lien.donnees or {}).get("manuel"):
                    trouve = client_par_code(libelle)
                    if trouve:
                        lien.client = trouve
                        journal.note(f"Compte « {libelle} » rattaché à {trouve.code_client} par son code client.")
                if noms.get(compte):
                    lien.libelle = libelle
                lien.vu_le = maintenant
                lien.save()
                liens[compte] = lien
            lien = liens.get(compte)
            _x, cree = ProduitInfomaniak.objects.update_or_create(id_externe=ident, defaults={
                "compte_externe": compte, "client_id": lien.client_id if lien else None,
                "service": str(brut.get("service_name") or "")[:40],
                "nom": str(brut.get("customer_name") or "")[:255],
                "nom_interne": str(brut.get("internal_name") or "")[:255],
                "expire_le": _jour(brut.get("expired_at"))})
            journal.cree() if cree else journal.maj()
        n = ProduitInfomaniak.objects.exclude(id_externe__in=vus).delete()[0]
        if n:
            journal.note(f"{n} produit(s) disparu(s) d'Infomaniak retiré(s).")

    def contexte_client(self, client, request):
        if not self._liens().filter(client=client).exists():
            return None
        return {"produits": list(client.produits_infomaniak.all())}
