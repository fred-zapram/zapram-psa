"""Annuaire officiel des entreprises : préremplissage et mise à jour des fiches.

Source : API Recherche d'entreprises de l'État (recherche-entreprises.api.gouv.fr),
ouverte et sans clé. Seul le texte recherché (nom ou SIREN) sort du CRM.
"""
import json
import urllib.error
import urllib.parse
import urllib.request

from django.conf import settings

URL = getattr(settings, "ANNUAIRE_ENTREPRISES_URL", "https://recherche-entreprises.api.gouv.fr/search")

# Tranches d'effectif de l'INSEE : on garde la borne basse.
TRANCHES = {"00": 0, "01": 1, "02": 3, "03": 6, "11": 10, "12": 20, "21": 50, "22": 100,
            "31": 200, "32": 250, "41": 500, "42": 1000, "51": 2000, "52": 5000, "53": 10000}

SECTIONS = {
    "A": "Agriculture, sylviculture et pêche", "B": "Industries extractives",
    "C": "Industrie manufacturière", "D": "Énergie", "E": "Eau, assainissement, déchets",
    "F": "Construction", "G": "Commerce, réparation automobile", "H": "Transports et entreposage",
    "I": "Hébergement et restauration", "J": "Information et communication",
    "K": "Finance et assurance", "L": "Immobilier",
    "M": "Activités spécialisées, scientifiques et techniques",
    "N": "Services administratifs et de soutien", "O": "Administration publique",
    "P": "Enseignement", "Q": "Santé et action sociale", "R": "Arts, spectacles, loisirs",
    "S": "Autres activités de services", "T": "Ménages employeurs", "U": "Activités extra-territoriales",
}


class AnnuaireIndisponible(Exception):
    pass


def _secteur(r):
    section = SECTIONS.get(r.get("section_activite_principale") or "", "")
    code = r.get("activite_principale") or ""
    if section and code:
        return f"{section} ({code})"[:100]
    return (section or code)[:100]


def _adresse_rue(siege):
    morceaux = [siege.get(k) for k in ("numero_voie", "indice_repetition", "type_voie", "libelle_voie")]
    rue = " ".join(str(m) for m in morceaux if m).strip()
    if not rue and siege.get("adresse"):
        # Repli : adresse complète, coupée avant le code postal.
        rue = str(siege["adresse"]).split(str(siege.get("code_postal") or "\0"))[0].strip(" ,")
    if siege.get("complement_adresse"):
        rue = f"{rue}, {siege['complement_adresse']}".strip(", ")
    return rue.title()[:200]


def _categorie(r, effectif):
    """Type de client probable : association (92xx), collectivité (72xx/73xx), sinon TPE ou PME."""
    nature = str(r.get("nature_juridique") or "")
    if nature.startswith("92"):
        return "association"
    if nature[:2] in ("72", "73"):
        return "collectivite"
    if effectif is None:
        return ""
    return "tpe" if effectif < 10 else "pme"


def normaliser(r):
    """Réponse de l'API → champs de la fiche."""
    siege = r.get("siege") or {}
    dirigeant = next((d for d in r.get("dirigeants") or [] if d.get("nom")), None)
    effectif = TRANCHES.get(r.get("tranche_effectif_salarie") or "")
    return {
        "siren": r.get("siren") or "",
        "nom": (r.get("nom_raison_sociale") or r.get("nom_complet") or "").strip()[:200],
        "nom_complet": (r.get("nom_complet") or "").strip(),
        "secteur": _secteur(r),
        "effectif": effectif,
        "categorie": _categorie(r, effectif),
        "active": r.get("etat_administratif") != "C",
        "creation": r.get("date_creation") or "",
        "adresse": _adresse_rue(siege),
        "code_postal": (siege.get("code_postal") or "")[:10],
        "commune": (siege.get("libelle_commune") or "").title()[:100],
        "dirigeant": " ".join(filter(None, [
            (dirigeant.get("prenoms") or "").split(" ")[0].title(), (dirigeant.get("nom") or "").upper()
        ])) if dirigeant else "",
        "qualite": (dirigeant or {}).get("qualite") or "",
    }


def rechercher(texte, limite=6):
    """Sociétés correspondant à un nom ou à un SIREN."""
    texte = (texte or "").strip()
    if len(texte) < 3:
        return []
    requete = urllib.parse.urlencode({"q": texte, "per_page": limite, "page": 1})
    appel = urllib.request.Request(f"{URL}?{requete}", headers={
        "Accept": "application/json", "User-Agent": "crm-interne"})
    try:
        with urllib.request.urlopen(appel, timeout=6) as reponse:
            donnees = json.load(reponse)
    except (urllib.error.URLError, TimeoutError, ValueError) as e:
        raise AnnuaireIndisponible(str(e)) from e
    return [normaliser(r) for r in donnees.get("results") or []]


def par_siren(siren):
    for r in rechercher(siren, limite=1):
        if r["siren"] == siren:
            return r
    return None
