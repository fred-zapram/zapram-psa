"""Stockage WebDAV minimal (bibliothèque standard, sans dépendance), base de Nextcloud et kDrive."""
import base64
import posixpath
from io import BytesIO
from urllib.error import HTTPError, URLError
from urllib.parse import quote, urlsplit
from urllib.request import Request, urlopen

from django.core.files.base import File
from django.core.files.storage import Storage
from django.utils.translation import gettext as _


class StockageWebDAV(Storage):
    """Un fournisseur WebDAV définit racine_dav() et, au besoin, traduire(nom)."""

    nom_serveur = "WebDAV"

    def __init__(self, utilisateur="", mot_de_passe="", timeout=30):
        self.utilisateur = utilisateur
        self.mot_de_passe = mot_de_passe
        self.timeout = timeout

    # --- À définir par le fournisseur ------------------------------------------------------------
    def racine_dav(self):
        """Adresse WebDAV de la racine du compte, sans « / » final."""
        raise NotImplementedError

    def traduire(self, nom):
        """Chemin du PSA (tel que rangé en base) → chemin vu par le compte WebDAV."""
        return nom.strip("/")

    # --- Requêtes --------------------------------------------------------------------------------
    def _url(self, nom, deja_traduit=False):
        chemin = nom.strip("/") if deja_traduit else self.traduire(nom)
        return f"{self.racine_dav()}/{quote(chemin)}"

    def _requete(self, methode, nom, donnees=None, en_tetes=None, deja_traduit=False):
        jeton = base64.b64encode(f"{self.utilisateur}:{self.mot_de_passe}".encode()).decode()
        req = Request(self._url(nom, deja_traduit), data=donnees, method=methode,
                      headers={"Authorization": f"Basic {jeton}", **(en_tetes or {})})
        return urlopen(req, timeout=self.timeout)  # noqa: S310 (URL fixée par les réglages)

    def _existe(self, nom, deja_traduit=False):
        try:
            self._requete("PROPFIND", nom, en_tetes={"Depth": "0"}, deja_traduit=deja_traduit).close()
            return True
        except HTTPError as e:
            if e.code == 404:
                return False
            raise

    def _creer_dossiers(self, nom):
        # On part du chemin vu par le compte : jamais de dossier parent créé chez lui par erreur.
        dossier = posixpath.dirname(self.traduire(nom))
        chemin = ""
        for partie in dossier.split("/"):
            if not partie:
                continue
            chemin = f"{chemin}/{partie}" if chemin else partie
            try:
                self._requete("MKCOL", chemin, deja_traduit=True).close()
            except HTTPError as e:
                # 405 : le dossier existe déjà. D'autres serveurs répondent autrement : on vérifie.
                if e.code != 405 and not self._existe(chemin, deja_traduit=True):
                    raise

    # --- Contrat Storage de Django ---------------------------------------------------------------
    def _save(self, nom, contenu):
        self._creer_dossiers(nom)
        contenu.seek(0)
        self._requete("PUT", nom, contenu.read()).close()
        return nom

    def _open(self, nom, mode="rb"):
        with self._requete("GET", nom) as r:
            return File(BytesIO(r.read()), name=posixpath.basename(nom))

    def exists(self, nom):
        return self._existe(nom)

    def delete(self, nom):
        try:
            self._requete("DELETE", nom).close()
        except HTTPError as e:
            if e.code != 404:
                raise

    def size(self, nom):
        with self._requete("HEAD", nom) as r:
            return int(r.headers.get("Content-Length") or 0)

    def url(self, nom):
        raise NotImplementedError(_("Les fichiers se téléchargent par le PSA ou le portail (accès contrôlé)."))

    # --- Ajouts du PSA ---------------------------------------------------------------------------
    def dossier_existe(self, nom):
        return self._existe(nom)

    def deplacer(self, source, destination):
        """Renomme un fichier ou un dossier (WebDAV MOVE), sans écraser la destination."""
        self._creer_dossiers(destination)
        self._requete("MOVE", source, en_tetes={"Destination": self._url(destination), "Overwrite": "F"}).close()

    def tester(self, dossier=""):
        """Ouvre la racine du compte (et le dossier donné). Renvoie un message ou lève ConnectionError."""
        hote = urlsplit(self.racine_dav()).netloc
        try:
            self._requete("PROPFIND", "", en_tetes={"Depth": "0"}, deja_traduit=True).close()
            if dossier and not self.dossier_existe(dossier):
                return (_("Connecté à %(hote)s (%(utilisateur)s), mais le dossier « %(dossier)s » n'existe pas encore.") % {"hote": hote, "utilisateur": self.utilisateur, "dossier": self.traduire(dossier)})
        except HTTPError as e:
            if e.code in (401, 403):
                raise ConnectionError((_("%(nom_serveur)s refuse l'accès (%(code)s) : identifiant ou mot de passe d'application à vérifier.") % {"nom_serveur": self.nom_serveur, "code": e.code})) from e
            raise ConnectionError((_("%(nom_serveur)s a répondu %(code)s.") % {"nom_serveur": self.nom_serveur, "code": e.code})) from e
        except (URLError, TimeoutError, OSError) as e:
            raise ConnectionError((_("%(nom_serveur)s ne répond pas (%(erreur)s).") % {"nom_serveur": self.nom_serveur, "erreur": getattr(e, 'reason', e)})) from e
        return (_("Connecté à %(hote)s (%(utilisateur)s).") % {"hote": hote, "utilisateur": self.utilisateur})
