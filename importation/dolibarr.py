"""Reprise des données d'un Dolibarr : tiers, contacts, contrats et produits.

Outil de migration, lancé une fois (commande `importer_dolibarr`) :

- la lecture passe par l'API REST de Dolibarr (clé d'un utilisateur en lecture seule), ou par un
  dossier de fichiers JSON enregistrés au préalable (`--sauvegarder`) pour relire tranquillement ;
- tout se fait dans une seule transaction. Sans `--appliquer`, elle est annulée à la fin : la
  simulation exécute exactement le même code que la reprise réelle et rend le même rapport ;
- relancer la reprise ne crée pas de doublon : un tiers déjà repris est reconnu par son code client
  Dolibarr (gardé en « ancien numéro client ») ou son SIREN, un contrat par sa référence, un contact
  par son e-mail ou son nom, un produit par sa référence. Une fiche existante n'est que complétée
  (champs vides), jamais écrasée.

Correspondances retenues :

| Dolibarr                                  | Zapram PSA                                              |
|-------------------------------------------|---------------------------------------------------------|
| tiers client ou prospect                  | Client (+ site principal) ; un fournisseur seul est ignoré |
| code client CUAAMM-XXXX                   | gardé tel quel comme code client (dossiers Nextcloud)   |
| tiers clos                                | statut « Ancien client »                                 |
| type de tiers (TE_SMALL, TE_PRIVATE…)     | type de client (TPE, PME, Particulier…)                  |
| identifiant professionnel 1 ou 2          | SIREN (un SIRET est réduit à son SIREN)                  |
| note publique / note privée               | notes / note privée                                      |
| contact (inactif = parti)                 | Contact rattaché au client                               |
| contrat validé + ses lignes de service    | Contrat (type choisi à la reprise) + services couverts   |
| produit ou service                        | Article du catalogue                                     |

Le parc n'existe pas dans un Dolibarr standard : il remonte des outils (Mosyle, Jamf, Datto RMM,
Intune) une fois les intégrations branchées. Les factures restent dans l'outil de facturation.
"""
import json
import re
import urllib.error
import urllib.parse
import urllib.request
from collections import Counter
from dataclasses import dataclass, field
from datetime import date, datetime
from decimal import Decimal, InvalidOperation, ROUND_HALF_UP
from pathlib import Path

from django.core.exceptions import ValidationError
from django.core.validators import validate_email
from django.db import transaction
from django.utils import timezone

from catalogue.models import Article
from clients.models import Client, Contact, Contrat, Site
from parc.models import ServiceCouvert

from .champs import normaliser

RESSOURCES = ("thirdparties", "contacts", "contracts", "products")
ELEMENTS = ("clients", "contacts", "contrats", "articles")
PAR_PAGE = 100
PAGES_MAX = 1000  # garde-fou : 100 000 fiches par ressource

CODE_CLIENT = re.compile(r"^CU\d{4}-\d{4}$")

# Types de tiers du dictionnaire Dolibarr (llx_c_typent).
CATEGORIES = {
    "TE_STARTUP": "tpe", "TE_SMALL": "tpe", "TE_MEDIUM": "pme", "TE_LARGE": "pme", "TE_GROUP": "pme",
    "TE_PRIVATE": "particulier", "TE_ADMIN": "collectivite", "TE_ASSOCIATION": "association",
}
# Unité de durée d'un service Dolibarr.
UNITES = {"h": "heure", "d": "jour", "m": "mois", "y": "an"}


class SourceIllisible(Exception):
    pass


class _Simulation(Exception):
    """Levée en fin de simulation pour annuler la transaction."""


# --- Lecture -----------------------------------------------------------------------

class SourceApi:
    """API REST de Dolibarr (module « API REST » activé, clé d'un utilisateur en lecture)."""

    def __init__(self, url, cle, timeout=30):
        url = url.rstrip("/")
        if not url.startswith(("https://", "http://")):
            raise SourceIllisible("L'adresse de Dolibarr commence par https://.")
        if not url.endswith("/api/index.php"):
            url += "/api/index.php"
        if not cle:
            raise SourceIllisible("Clé d'API Dolibarr absente (PSA_DOLIBARR_CLE ou PSA_DOLIBARR_CLE_FILE).")
        self.url, self.cle, self.timeout = url, cle, timeout

    def _get(self, chemin, params=None):
        url = f"{self.url}/{chemin}"
        if params:
            url += "?" + urllib.parse.urlencode(params)
        requete = urllib.request.Request(url, headers={"DOLAPIKEY": self.cle, "Accept": "application/json"})
        try:
            with urllib.request.urlopen(requete, timeout=self.timeout) as reponse:
                return json.loads(reponse.read().decode("utf-8") or "null")
        except urllib.error.HTTPError as e:
            if e.code == 404:  # Dolibarr répond 404 quand une page est vide
                return None
            if e.code in (401, 403):
                raise SourceIllisible(f"Dolibarr refuse la clé d'API ({e.code}) sur « {chemin} ».") from e
            raise SourceIllisible(f"Dolibarr répond {e.code} sur « {chemin} ».") from e
        except (urllib.error.URLError, TimeoutError, OSError) as e:
            raise SourceIllisible(f"Dolibarr injoignable ({e}).") from e
        except ValueError as e:
            raise SourceIllisible(f"Réponse de Dolibarr illisible sur « {chemin} ».") from e

    def lire(self, ressource):
        fiches = []
        for page in range(PAGES_MAX):
            lot = self._get(ressource, {"limit": PAR_PAGE, "page": page,
                                        "sortfield": "t.rowid", "sortorder": "ASC"})
            if not lot:
                break
            if not isinstance(lot, list):
                raise SourceIllisible(f"Réponse inattendue de Dolibarr pour « {ressource} ».")
            fiches.extend(lot)
            if len(lot) < PAR_PAGE:
                break
        if ressource == "contracts":
            for contrat in fiches:
                if "lines" not in contrat and contrat.get("id"):
                    contrat["lines"] = self._get(f"contracts/{contrat['id']}/lines") or []
        return fiches


class SourceDossier:
    """Fichiers thirdparties.json, contacts.json… (réponses de l'API, voir `sauvegarder`)."""

    def __init__(self, dossier):
        self.dossier = Path(dossier)
        if not self.dossier.is_dir():
            raise SourceIllisible(f"Dossier {dossier} introuvable.")

    def lire(self, ressource):
        fichier = self.dossier / f"{ressource}.json"
        if not fichier.exists():
            return []
        try:
            donnees = json.loads(fichier.read_text(encoding="utf-8"))
        except (OSError, ValueError) as e:
            raise SourceIllisible(f"{fichier.name} illisible ({e}).") from e
        if not isinstance(donnees, list):
            raise SourceIllisible(f"{fichier.name} : une liste de fiches est attendue.")
        return donnees


def sauvegarder(source, dossier):
    """Enregistre les réponses de Dolibarr en JSON : la reprise peut ensuite se rejouer sans réseau."""
    dossier = Path(dossier)
    dossier.mkdir(parents=True, exist_ok=True)
    compte = {}
    for ressource in RESSOURCES:
        fiches = source.lire(ressource)
        (dossier / f"{ressource}.json").write_text(
            json.dumps(fiches, ensure_ascii=False, indent=1), encoding="utf-8")
        compte[ressource] = len(fiches)
    return compte


# --- Conversions ---------------------------------------------------------------------

def _texte(valeur, longueur=None):
    if valeur is None or isinstance(valeur, (dict, list)):
        return ""
    texte = re.sub(r"\s*\n\s*", ", ", str(valeur).strip())
    return texte[:longueur] if longueur else texte


def _note(valeur):
    """Note Dolibarr (souvent du HTML léger) → texte brut."""
    if not valeur:
        return ""
    texte = re.sub(r"<br\s*/?>|</p>|</div>", "\n", str(valeur), flags=re.I)
    texte = re.sub(r"<[^>]+>", "", texte)
    for entite, car in (("&nbsp;", " "), ("&amp;", "&"), ("&lt;", "<"), ("&gt;", ">"), ("&#39;", "'"),
                        ("&quot;", '"')):
        texte = texte.replace(entite, car)
    return re.sub(r"\n{3,}", "\n\n", texte).strip()


def _entier(valeur, defaut=0):
    try:
        return int(float(str(valeur).strip()))
    except (TypeError, ValueError):
        return defaut


def _decimal(valeur):
    if valeur in (None, ""):
        return None
    try:
        d = Decimal(str(valeur).strip())
    except InvalidOperation:
        return None
    if not d.is_finite():
        return None
    return d.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)


def _date(valeur):
    """Horodatage Unix (l'API renvoie des secondes) ou date ISO → date ; None si absente."""
    if valeur in (None, "", 0, "0"):
        return None
    texte = str(valeur).strip()
    if re.fullmatch(r"-?\d+(\.\d+)?", texte):
        try:
            return timezone.localtime(datetime.fromtimestamp(float(texte), tz=timezone.get_current_timezone())).date()
        except (OverflowError, OSError, ValueError):
            return None
    try:
        return date.fromisoformat(texte[:10])
    except ValueError:
        return None


def _email(valeur):
    texte = _texte(valeur).lower()
    if not texte:
        return ""
    try:
        validate_email(texte)
    except ValidationError:
        return None
    return texte


def _siren(tiers):
    for cle in ("idprof1", "idprof2"):
        chiffres = re.sub(r"\D", "", str(tiers.get(cle) or ""))
        if len(chiffres) in (9, 14):
            return chiffres[:9]
    return ""


def _completer(obj, valeurs):
    """Remplit les seuls champs vides ; renvoie la liste des champs changés."""
    changes = []
    for code, valeur in valeurs.items():
        if valeur in ("", None) or getattr(obj, code) not in ("", None):
            continue
        setattr(obj, code, valeur)
        changes.append(code)
    return changes


# --- Rapport -------------------------------------------------------------------------

@dataclass
class Rapport:
    compte: dict = field(default_factory=lambda: {e: Counter() for e in ELEMENTS})
    lignes: list = field(default_factory=list)  # (élément, action, titre, message)

    def noter(self, element, action, titre, message=""):
        self.compte[element][action] += 1
        self.lignes.append((element, action, str(titre), message))

    def problemes(self):
        return [ligne for ligne in self.lignes if ligne[1] == "erreur" or ligne[3]]


# --- Reprise -------------------------------------------------------------------------

class Reprise:
    def __init__(self, source, *, type_contrat=Contrat.Type.MAINTENANCE, garder_codes=True,
                 elements=ELEMENTS, responsable=None):
        if type_contrat not in Contrat.Type.values:
            raise ValueError(f"Type de contrat inconnu : {type_contrat}")
        self.source = source
        self.type_contrat = type_contrat
        self.garder_codes = garder_codes
        self.elements = set(elements)
        self.responsable = responsable
        self.rapport = Rapport()
        self.clients = {}  # id du tiers Dolibarr → Client

    def lancer(self, appliquer=False):
        """Toute la reprise dans une transaction, annulée à la fin si `appliquer` est faux."""
        # Tout est lu avant d'écrire : une source qui lâche en route n'interrompt pas la reprise.
        donnees = {r: self.source.lire(r) for r in self._ressources()}
        try:
            with transaction.atomic():
                # Les tiers sont toujours lus : contacts et contrats s'y rattachent.
                self._tiers(donnees["thirdparties"], ecrire="clients" in self.elements)
                if "contacts" in self.elements:
                    self._contacts(donnees["contacts"])
                if "contrats" in self.elements:
                    self._contrats(donnees["contracts"])
                if "articles" in self.elements:
                    self._produits(donnees["products"])
                if not appliquer:
                    raise _Simulation
        except _Simulation:
            pass
        return self.rapport

    def _ressources(self):
        ressources = ["thirdparties"]
        for element, ressource in (("contacts", "contacts"), ("contrats", "contracts"), ("articles", "products")):
            if element in self.elements:
                ressources.append(ressource)
        return ressources

    def _une(self, element, titre, fonction, *args):
        """Une fiche dans son point de sauvegarde : une fiche fautive ne bloque pas les autres."""
        try:
            with transaction.atomic():
                return fonction(*args)
        except ValidationError as e:
            self.rapport.noter(element, "erreur", titre, " ".join(e.messages))
        except Exception as e:  # noqa: BLE001 — on rapporte et on passe à la suivante
            self.rapport.noter(element, "erreur", titre, f"écriture impossible ({e.__class__.__name__}: {e})")
        return None

    # --- Tiers → clients ---

    def _index_clients(self):
        index = {"ref": {}, "siren": {}, "code": {}}
        for c in Client.objects.only("pk", "reference_externe", "siren", "code_client"):
            if c.reference_externe:
                index["ref"].setdefault(normaliser(c.reference_externe), c)
            if c.siren:
                index["siren"].setdefault(c.siren, c)
            index["code"].setdefault(c.code_client, c)
        return index

    def _tiers(self, fiches, ecrire=True):
        index = self._index_clients()
        for t in fiches:
            titre = _texte(t.get("name") or t.get("nom")) or f"tiers {t.get('id')}"
            if _entier(t.get("client")) == 0:
                if ecrire:
                    self.rapport.noter("clients", "ignore", titre, "fournisseur seul")
                continue
            if not ecrire:
                existant = self._existant(index, t)
                if existant is not None:
                    self.clients[str(t.get("id"))] = existant
                continue
            client = self._une("clients", titre, self._tiers_un, t, titre, index)
            if client is not None:
                self.clients[str(t.get("id"))] = client

    def _existant(self, index, t):
        code = _texte(t.get("code_client"))
        ref = normaliser(code or f"DOLIBARR-{t.get('id')}")
        siren = _siren(t)
        return (index["ref"].get(ref) or (index["siren"].get(siren) if siren else None)
                or (index["code"].get(code) if code else None))

    def _tiers_un(self, t, titre, index):
        avertissements = []
        code = _texte(t.get("code_client"))
        categorie = CATEGORIES.get(_texte(t.get("typent_code")).upper(), "")
        if _entier(t.get("status"), 1) == 0:
            statut = Client.Statut.ANCIEN
        elif _entier(t.get("client")) == 2:
            statut = Client.Statut.PROSPECT
        else:
            statut = Client.Statut.CLIENT
        email = _email(t.get("email"))
        if email is None:
            avertissements.append(f"e-mail « {t.get('email')} » invalide, ignoré")
            email = ""
        siren = _siren(t)
        if siren and categorie == "particulier":
            avertissements.append("SIREN ignoré pour un particulier")
            siren = ""
        valeurs = {
            "nom": _texte(t.get("name") or t.get("nom"), 200),
            "categorie": categorie,
            "statut": statut,
            "reference_externe": (code or f"DOLIBARR-{t.get('id')}")[:50],
            "siren": siren,
            "email": email,
            "telephone": _texte(t.get("phone"), 30),
            "notes": _note(t.get("note_public")),
            "note_privee": _note(t.get("note_private")),
        }
        if not valeurs["nom"]:
            raise ValidationError("tiers sans nom")
        site = {"adresse": _texte(t.get("address"), 200), "code_postal": _texte(t.get("zip"), 10),
                "commune": _texte(t.get("town"), 100)}
        existant = self._existant(index, t)
        if existant is None:
            client = Client(responsable=self.responsable, **valeurs)
            if self.garder_codes and CODE_CLIENT.match(code) and code not in index["code"]:
                client.code_client = code
            elif code and self.garder_codes:
                avertissements.append(f"code {code} non repris (format ou déjà pris) : nouveau code attribué")
            client.clean()
            client.save()
            if any(site.values()):
                Site.objects.create(client=client, nom="Siège" if client.siren else "Principal", **site)
            index["ref"][normaliser(valeurs["reference_externe"])] = client
            if client.siren:
                index["siren"].setdefault(client.siren, client)
            index["code"][client.code_client] = client
            self.rapport.noter("clients", "cree", f"{client.code_client} {client.nom}", "; ".join(avertissements))
            return client
        client = Client.objects.get(pk=existant.pk)
        changes = _completer(client, valeurs)
        if changes:
            client.clean()
            client.save()
        site_existant = client.sites.first()
        if site_existant is None and any(site.values()):
            Site.objects.create(client=client, nom="Siège" if client.siren else "Principal", **site)
            changes.append("site")
        elif site_existant is not None and _completer(site_existant, site):
            site_existant.save()
            changes.append("site")
        action = "complete" if changes else "inchange"
        self.rapport.noter("clients", action, f"{client.code_client} {client.nom}", "; ".join(avertissements))
        return client

    # --- Contacts ---

    def _contacts(self, fiches):
        for c in fiches:
            titre = " ".join(filter(None, (_texte(c.get("firstname")), _texte(c.get("lastname"))))) \
                or f"contact {c.get('id')}"
            client = self.clients.get(str(c.get("socid") or ""))
            if client is None:
                self.rapport.noter("contacts", "ignore", titre,
                                   "sans tiers" if not c.get("socid") else "tiers non repris")
                continue
            self._une("contacts", titre, self._contact_un, c, titre, client)

    def _contact_un(self, c, titre, client):
        avertissements = []
        email = _email(c.get("email"))
        if email is None:
            avertissements.append(f"e-mail « {c.get('email')} » invalide, ignoré")
            email = ""
        valeurs = {"nom": _texte(c.get("lastname"), 100), "prenom": _texte(c.get("firstname"), 100),
                   "role": _texte(c.get("poste"), 100), "email": email,
                   "telephone": _texte(c.get("phone_pro") or c.get("phone_perso"), 30),
                   "mobile": _texte(c.get("phone_mobile"), 30)}
        if not valeurs["nom"]:
            valeurs["nom"], valeurs["prenom"] = valeurs["prenom"], ""
        if not valeurs["nom"]:
            raise ValidationError("contact sans nom")
        existant = None
        for x in client.contacts.all():
            if (email and x.email.lower() == email) or (
                    normaliser(x.nom) == normaliser(valeurs["nom"])
                    and normaliser(x.prenom) == normaliser(valeurs["prenom"])):
                existant = x
                break
        libelle = f"{titre} ({client.code_client})"
        if existant is None:
            contact = Contact(**valeurs)
            statut = c.get("statut", c.get("status"))
            if statut not in (None, "") and _entier(statut, 1) == 0:
                contact.parti_le = timezone.now()
                avertissements.append("inactif dans Dolibarr : marqué parti")
            contact.save()
            contact.clients.add(client)
            self.rapport.noter("contacts", "cree", libelle, "; ".join(avertissements))
            return contact
        changes = _completer(existant, valeurs)
        if changes:
            existant.save()
        self.rapport.noter("contacts", "complete" if changes else "inchange", libelle, "; ".join(avertissements))
        return existant

    # --- Contrats ---

    def _contrats(self, fiches):
        for k in fiches:
            ref = _texte(k.get("ref")) or f"contrat {k.get('id')}"
            statut = _entier(k.get("statut", k.get("status")), 1)
            if statut == 0:
                self.rapport.noter("contrats", "ignore", ref, "brouillon")
                continue
            client = self.clients.get(str(k.get("socid") or ""))
            if client is None:
                self.rapport.noter("contrats", "ignore", ref, "tiers non repris")
                continue
            self._une("contrats", ref, self._contrat_un, k, ref, client)

    def _contrat_un(self, k, ref, client):
        if client.contrats.filter(intitule__startswith=f"{ref} ").exists() or \
                client.contrats.filter(intitule=ref).exists():
            self.rapport.noter("contrats", "inchange", f"{ref} ({client.code_client})")
            return None
        lignes = [ligne for ligne in (k.get("lines") or []) if isinstance(ligne, dict)]
        debuts, fins, actives = [], [], []
        for ligne in lignes:
            debut = _date(ligne.get("date_start") or ligne.get("date_ouverture")
                          or ligne.get("date_ouverture_prevue"))
            fin = _date(ligne.get("date_end") or ligne.get("date_fin_validite") or ligne.get("date_cloture"))
            if debut:
                debuts.append(debut)
            fins.append(fin)
            if _entier(ligne.get("statut", ligne.get("status")), 4) != 5:  # 5 = service fermé
                actives.append(ligne)
        debut = min(debuts) if debuts else _date(k.get("date_contrat") or k.get("date_creation"))
        if debut is None:
            raise ValidationError("aucune date de début (ni sur le contrat, ni sur ses lignes)")
        fin = max(fins) if fins and all(fins) else None
        if fin and fin < debut:
            fin = None
        montant = sum((_decimal(ligne.get("total_ht")) or Decimal("0")) for ligne in (actives or lignes))
        libelle = _texte(k.get("ref_customer")) or (
            _texte(lignes[0].get("product_label") or lignes[0].get("label")) if lignes else "")
        contrat = Contrat(client=client, type=self.type_contrat, debut=debut, fin=fin,
                          intitule=(f"{ref} · {libelle}" if libelle else ref)[:200],
                          montant_ht=montant or None)
        contrat.clean()
        contrat.save()
        for ligne in lignes:
            service = _texte(ligne.get("product_label") or ligne.get("label") or ligne.get("libelle")
                             or _note(ligne.get("description") or ligne.get("desc")).split("\n")[0], 200)
            if not service:
                continue
            notes = " · ".join(filter(None, (_texte(ligne.get("product_ref")),
                                             "fermé" if ligne not in actives else "")))
            ServiceCouvert.objects.create(contrat=contrat, libelle=service,
                                          quantite=max(1, _entier(ligne.get("qty"), 1)), notes=notes[:300])
        message = "" if lignes else "contrat sans ligne"
        self.rapport.noter("contrats", "cree", f"{contrat.intitule} ({client.code_client})", message)
        return contrat

    # --- Produits → articles ---

    def _produits(self, fiches):
        index = {normaliser(a.reference): a for a in Article.objects.only("pk", "reference")}
        for p in fiches:
            titre = _texte(p.get("ref")) or _texte(p.get("label")) or f"produit {p.get('id')}"
            self._une("articles", titre, self._produit_un, p, titre, index)

    def _produit_un(self, p, titre, index):
        avertissements = []
        ref = _texte(p.get("ref"), 40)
        ean = re.sub(r"\D", "", str(p.get("barcode") or ""))
        if ean and len(ean) not in (8, 12, 13, 14):
            avertissements.append(f"code-barres « {p.get('barcode')} » ignoré")
            ean = ""
        tva = _decimal(p.get("tva_tx"))
        valeurs = {
            "type": Article.Type.SERVICE if _entier(p.get("type")) == 1 else Article.Type.PRODUIT,
            "libelle": _texte(p.get("label"), 200) or ref,
            "description": _note(p.get("description")),
            "ean": ean,
            "prix_vente_ht": _decimal(p.get("price")),
            "prix_achat_ht": _decimal(p.get("cost_price")) or _decimal(p.get("pmp")) or None,
            "taux_tva": tva if tva is not None and Decimal("0") <= tva < Decimal("100") else Decimal("20"),
            "unite": UNITES.get(_texte(p.get("duration_unit")).lower(), Article.Unite.PIECE),
            "actif": _entier(p.get("status"), 1) == 1,
        }
        if not valeurs["libelle"]:
            raise ValidationError("produit sans libellé")
        existant = index.get(normaliser(ref)) if ref else None
        if existant is None:
            article = Article(reference=ref, **valeurs)
            article.save()
            index[normaliser(article.reference)] = article
            self.rapport.noter("articles", "cree", f"{article.reference} {article.libelle}",
                               "; ".join(avertissements))
            return article
        article = Article.objects.get(pk=existant.pk)
        valeurs.pop("actif")
        valeurs.pop("taux_tva")  # jamais « vides » : on ne les touche pas
        changes = _completer(article, valeurs)
        if changes:
            article.save()
        self.rapport.noter("articles", "complete" if changes else "inchange",
                           f"{article.reference} {article.libelle}", "; ".join(avertissements))
        return article
