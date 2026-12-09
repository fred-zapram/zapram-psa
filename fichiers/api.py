"""Base des serveurs de fichiers sans WebDAV (Dropbox, OneDrive, Google Drive, partage SMB).

Un fournisseur écrit six opérations sur des chemins déjà traduits (« Dossier/CLIENTS/CU2701-0001/a.pdf ») :
ecrire, lire, infos, supprimer, renommer, creer_dossier, plus tester_acces(). La base assure le
contrat Storage de Django, le préfixe de dossier, la création des dossiers parents et le refus
d'écraser lors d'un déplacement. Les erreurs sont des OSError (les écrans les attrapent déjà).
"""
import json
import posixpath
import time
import urllib.error
import urllib.parse
import urllib.request
from io import BytesIO

from django.core.files.base import File
from django.core.files.storage import Storage
from django.utils.translation import gettext as _, gettext_lazy


class ErreurServeurFichiers(OSError):
    def __init__(self, message, code=None):
        super().__init__(message)
        self.code = code


class StockageAPI(Storage):
    nom_serveur = gettext_lazy("Serveur de fichiers")
    cree_les_parents = False  # vrai si ecrire() crée lui-même les dossiers manquants

    def __init__(self, dossier="", timeout=60):
        self.dossier = (dossier or "").strip("/")
        self.timeout = timeout

    # --- À écrire par chaque fournisseur -----------------------------------------------------------
    def ecrire(self, chemin, octets):
        raise NotImplementedError

    def lire(self, chemin):
        raise NotImplementedError

    def infos(self, chemin):
        """None si absent, sinon {"dossier": bool, "taille": int}."""
        raise NotImplementedError

    def supprimer(self, chemin):
        """Supprime ; ne dit rien si l'élément est déjà absent."""
        raise NotImplementedError

    def renommer(self, source, destination):
        raise NotImplementedError

    def creer_dossier(self, chemin):
        """Crée un dossier ; ne dit rien s'il existe déjà."""
        raise NotImplementedError

    def tester_acces(self):
        """Vérifie les accès. Renvoie « Connecté à … » ou lève une OSError."""
        raise NotImplementedError

    # --- Chemins -----------------------------------------------------------------------------------
    def traduire(self, nom):
        nom = nom.strip("/")
        return f"{self.dossier}/{nom}".strip("/") if self.dossier else nom

    def _creer_parents(self, chemin):
        dossier = posixpath.dirname(chemin)
        if not dossier or self.infos(dossier):
            return
        partiel = ""
        for partie in dossier.split("/"):
            partiel = f"{partiel}/{partie}" if partiel else partie
            if not self.infos(partiel):
                self.creer_dossier(partiel)

    # --- Contrat Storage de Django -----------------------------------------------------------------
    def _save(self, nom, contenu):
        chemin = self.traduire(nom)
        if not self.cree_les_parents:
            self._creer_parents(chemin)
        contenu.seek(0)
        self.ecrire(chemin, contenu.read())
        return nom

    def _open(self, nom, mode="rb"):
        return File(BytesIO(self.lire(self.traduire(nom))), name=posixpath.basename(nom))

    def exists(self, nom):
        return self.infos(self.traduire(nom)) is not None

    def delete(self, nom):
        self.supprimer(self.traduire(nom))

    def size(self, nom):
        infos = self.infos(self.traduire(nom))
        if infos is None:
            raise FileNotFoundError(nom)
        return infos["taille"]

    def url(self, nom):
        raise NotImplementedError(_("Les fichiers se téléchargent par le PSA ou le portail (accès contrôlé)."))

    # --- Ajouts du PSA -----------------------------------------------------------------------------
    def dossier_existe(self, nom):
        infos = self.infos(self.traduire(nom))
        return bool(infos and infos["dossier"])

    def deplacer(self, source, destination):
        """Renomme un fichier ou un dossier, sans écraser la destination."""
        cible = self.traduire(destination)
        if self.infos(cible) is not None:
            raise FileExistsError(destination)
        self._creer_parents(cible)
        self.renommer(self.traduire(source), cible)

    def tester(self, dossier=""):
        try:
            message = self.tester_acces()
            if dossier and not self.dossier_existe(dossier):
                message += (_(" Le dossier « %(dossier)s » n'existe pas encore.") % {"dossier": self.traduire(dossier)})
        except OSError as e:
            raise ConnectionError(f"{self.nom_serveur} : {e}") from e
        return message


# --- Outils HTTP (bibliothèque standard) -----------------------------------------------------------
def http(methode, url, *, jeton=None, corps=None, json_corps=None, formulaire=None, entetes=None, timeout=60):
    """Renvoie (code, en-têtes, octets). Les erreurs HTTP remontent en ErreurServeurFichiers(code=…)."""
    tetes = {"User-Agent": "Zapram-PSA", **(entetes or {})}
    if json_corps is not None:
        corps = json.dumps(json_corps).encode()
        tetes["Content-Type"] = "application/json"
    elif formulaire is not None:
        corps = urllib.parse.urlencode(formulaire).encode()
        tetes["Content-Type"] = "application/x-www-form-urlencoded"
    if jeton:
        tetes["Authorization"] = f"Bearer {jeton}"
    req = urllib.request.Request(url, data=corps, method=methode, headers=tetes)
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:  # noqa: S310 (adresses fixes des API)
            return r.status, r.headers, r.read()
    except urllib.error.HTTPError as e:
        detail = e.read().decode(errors="replace")[:300] if e.fp else ""
        raise ErreurServeurFichiers((_("réponse %(code)s de %(netloc)s. %(detail)s") % {"code": e.code, "netloc": urllib.parse.urlsplit(url).netloc, "detail": detail}).strip(),
                                    code=e.code) from e
    except (urllib.error.URLError, TimeoutError) as e:
        raise ErreurServeurFichiers((_("%(netloc)s ne répond pas (%(erreur)s).") % {"netloc": urllib.parse.urlsplit(url).netloc, "erreur": getattr(e, 'reason', e)})) from e


def http_json(*args, **kwargs):
    _, _, contenu = http(*args, **kwargs)
    return json.loads(contenu) if contenu else {}


class JetonEnCache:
    """Jeton d'accès OAuth gardé jusqu'à une minute avant son expiration."""

    def __init__(self, obtenir):
        self._obtenir = obtenir  # fonction qui renvoie (jeton, durée en secondes)
        self._jeton, self._fin = None, 0

    def __call__(self):
        if not self._jeton or time.monotonic() > self._fin:
            self._jeton, duree = self._obtenir()
            self._fin = time.monotonic() + max(int(duree or 3600) - 60, 30)
        return self._jeton
