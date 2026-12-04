"""Lecture des appareils remontés par chaque outil (MDM, RMM), sous une forme commune.

Chaque source renvoie des `Releve` déjà rattachés à un client du PSA. Une source dont l'application
n'est pas installée (connecteur pas encore livré) ou qui n'a rien remonté ne renvoie rien.
Pour ajouter un outil : écrire une fonction `releves_<code>()` et l'ajouter à LECTEURS.
"""
from dataclasses import dataclass
from datetime import datetime

from django.apps import apps
from django.utils.translation import gettext as _


@dataclass
class Releve:
    source: str
    id_source: str
    client_id: int
    type: str
    nom: str = ""
    modele: str = ""
    numero_serie: str = ""
    systeme: str = ""
    utilisateur: str = ""
    utilisateur_email: str = ""
    dernier_contact: datetime | None = None


def _modele(app_label, nom):
    if not apps.is_installed(app_label):
        return None
    try:
        return apps.get_model(app_label, nom)
    except LookupError:
        return None


def _email(valeur):
    valeur = (valeur or "").strip()
    return valeur if "@" in valeur else ""


def type_apple(systeme, modele=""):
    """Type d'un appareil Apple d'après son système ou son modèle."""
    s, m = (systeme or "").lower(), (modele or "").lower()
    if "ipad" in m or s == "ipados":
        return "tablette"
    if "iphone" in m or s in ("ios", "iphone"):
        return "mobile"
    if s in ("mac", "macos") or "mac" in m:
        return "ordinateur"
    if s in ("tvos", "visionos") or "apple tv" in m:
        return "autre"
    return "ordinateur"


def type_datto(categorie, type_):
    t = f"{categorie} {type_}".lower()
    if "server" in t or "esxi" in t:
        return "serveur"
    if "printer" in t:
        return "imprimante"
    if "network" in t or "router" in t or "switch" in t or "firewall" in t:
        return "reseau"
    if "mobile" in t or "phone" in t:
        return "mobile"
    if "tablet" in t:
        return "tablette"
    return "ordinateur"


def type_intune(systeme, modele=""):
    s = (systeme or "").lower()
    if s in ("ios", "ipados"):
        return type_apple(s, modele)
    if s == "android":
        return "tablette" if "tab" in (modele or "").lower() else "mobile"
    return "ordinateur"


def releves_mosyle():
    Modele = _modele("integrations_mosyle", "AppareilMosyle")
    if Modele is None:
        return
    for a in Modele.objects.all():
        yield Releve("mosyle", a.udid, a.client_id, type_apple(a.systeme, a.modele), a.nom, a.modele,
                     a.numero_serie, f"{a.libelle_systeme} {a.version_systeme}".strip(), a.utilisateur,
                     _email(a.utilisateur_email), a.dernier_contact)


def releves_jamf():
    Modele = _modele("integrations_jamf", "AppareilJamf")
    if Modele is None:
        return
    for a in Modele.objects.filter(site__client__isnull=False).select_related("site"):
        type_ = "ordinateur" if a.type == "ordinateur" else type_apple("ios", a.modele)
        yield Releve("jamf", a.uid, a.site.client_id, type_, a.nom, a.modele, a.numero_serie, a.systeme,
                     a.utilisateur, _email(a.utilisateur_email), a.dernier_contact)


def releves_datto():
    Modele = _modele("integrations_datto", "AppareilDatto")
    if Modele is None:
        return
    for a in Modele.objects.filter(site__client__isnull=False).select_related("site"):
        yield Releve("datto", a.uid, a.site.client_id, type_datto(a.categorie, a.type), a.nom_hote, "",
                     "", a.systeme, a.dernier_utilisateur, "", a.vu_le)


def releves_intune():
    Modele = _modele("integrations_intune", "AppareilIntune")
    if Modele is None:
        return
    for a in Modele.objects.filter(locataire__client__isnull=False).select_related("locataire"):
        modele = " ".join(filter(None, [a.fabricant, a.modele]))
        yield Releve("intune", a.uid, a.locataire.client_id, type_intune(a.systeme, a.modele), a.nom, modele,
                     a.numero_serie, f"{a.systeme} {a.version_systeme}".strip(), a.utilisateur,
                     _email(a.utilisateur_email), a.dernier_contact)


# Ordre = priorité : la première source qui remonte un appareil fournit son nom, son modèle, etc.
LECTEURS = {"mosyle": releves_mosyle, "jamf": releves_jamf, "intune": releves_intune, "datto": releves_datto}


def tous_les_releves():
    for lire in LECTEURS.values():
        yield from lire()
