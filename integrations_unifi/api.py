"""Lecture de l'API UniFi Site Manager (https://api.ui.com, v1) et mise en forme pour le PSA.

Lecture seule : consoles (hôtes), sites et équipements des consoles dont le compte UI de la société
est propriétaire ou super-administrateur. Réponses : {"data": [...], "nextToken": "..."}.
"""
import re
from django.utils.translation import gettext as _

TAILLE_PAGE = 100
PAGES_MAX = 50  # garde-fou contre un jeton de pagination qui boucle

# Code client du PSA (CUAAMM-XXXX) écrit dans le nom ou la description d'un site UniFi.
CODE_CLIENT = re.compile(r"\bCU\d{4}-\d{4}\b", re.I)


SEPARATEURS_CLES = re.compile(r"[\s,;]+")


def cles(valeur):
    """Clés d'API d'un secret : séparées par des espaces, virgules, points-virgules ou retours à la ligne."""
    vues = []
    for c in SEPARATEURS_CLES.split(valeur or ""):
        if c and c not in vues:
            vues.append(c)
    return vues


def sans_doublon(elements, cle_de):
    """Garde le premier de chaque élément vu par plusieurs clés (même console ou même site)."""
    vus, resultat = set(), []
    for e in elements:
        k = cle_de(e)
        if k and k in vus:
            continue
        vus.add(k)
        resultat.append(e)
    return resultat


def cle_brute(s):
    """Identifiant d'un site tel que renvoyé par l'API (avant mise en forme), comme cle()."""
    return f"{s.get('hostId') or ''}/{s.get('siteId') or ''}"


def liste(requete, url, params=None):
    """Toutes les pages d'une liste. `requete(url, params)` renvoie le JSON décodé."""
    params = dict(params or {}, pageSize=str(TAILLE_PAGE))
    resultats, jeton = [], None
    for _x in range(PAGES_MAX):
        if jeton:
            params["nextToken"] = jeton
        corps = requete(url, params) or {}
        resultats.extend(corps.get("data") or [])
        suivant = corps.get("nextToken")
        if not suivant or suivant == jeton:
            break
        jeton = suivant
    return resultats


def _entier(v):
    try:
        return int(v or 0)
    except (TypeError, ValueError):
        return 0


def site(s):
    """Site de l'API → dict enregistré dans LienExterne.donnees (JSON)."""
    meta = s.get("meta") or {}
    stats = s.get("statistics") or {}
    c = stats.get("counts") or {}
    wan = (stats.get("percentages") or {}).get("wanUptime")
    return {
        "site_id": str(s.get("siteId") or ""),
        "host_id": str(s.get("hostId") or ""),
        "nom": meta.get("desc") or meta.get("name") or _("Site sans nom"),
        "nom_interne": meta.get("name") or "",
        "fuseau": meta.get("timezone") or "",
        "fai": (stats.get("ispInfo") or {}).get("name") or "",
        "passerelle": (stats.get("gateway") or {}).get("shortname") or "",
        "equipements": _entier(c.get("totalDevice")),
        "hors_ligne": _entier(c.get("offlineDevice")),
        "clients_wifi": _entier(c.get("wifiClient")),
        "clients_filaires": _entier(c.get("wiredClient")),
        "mises_a_jour": _entier(c.get("pendingUpdateDevice")),
        "alertes_critiques": _entier(c.get("criticalNotification")),
        "incidents_internet": len(stats.get("internetIssues") or []),
        "disponibilite_wan": float(wan) if isinstance(wan, (int, float)) and not isinstance(wan, bool) else None,
        "droit": s.get("permission") or "",
    }


def equipement(d):
    statut = (d.get("status") or "").lower()
    firmware = d.get("firmwareStatus") or ""
    return {
        "id": str(d.get("id") or ""),
        "mac": d.get("mac") or "",
        "nom": d.get("name") or d.get("model") or "Équipement",
        "modele": d.get("model") or d.get("shortname") or "",
        "ip": d.get("ip") or "",
        "gamme": d.get("productLine") or "",
        "en_ligne": statut == "online",
        "statut": statut,
        "version": d.get("version") or "",
        "maj": bool(d.get("updateAvailable")) or firmware not in ("", "upToDate"),
        "console": bool(d.get("isConsole")),
    }


def cle(s):
    """Identifiant stable d'un site : console/site (un siteId seul n'est unique que sur sa console)."""
    return f"{s['host_id']}/{s['site_id']}"


def assembler(sites_api, appareils_api):
    """Sites mis en forme, avec leurs équipements.

    L'API range les équipements par console, pas par site : sur une console à un seul site
    (le cas des petits clients), on les rattache à ce site ; sinon on garde seulement les compteurs.
    """
    sites = [site(s) for s in sites_api]
    par_console, noms_console = {}, {}
    for groupe in appareils_api:
        host_id = str(groupe.get("hostId") or "")
        par_console.setdefault(host_id, []).extend(equipement(d) for d in groupe.get("devices") or [])
        if groupe.get("hostName"):
            noms_console[host_id] = str(groupe["hostName"])
    nb_sites = {}
    for s in sites:
        nb_sites[s["host_id"]] = nb_sites.get(s["host_id"], 0) + 1
    for s in sites:
        # UniFi nomme « Default » le site unique d'une console : on lui préfère le nom de la console.
        s["console"] = noms_console.get(s["host_id"], "")
        if s["console"] and _generique(s["nom"]):
            s["nom"] = s["console"]
        elif s["console"] and nb_sites[s["host_id"]] > 1:
            s["nom"] = f"{s['console']} · {s['nom']}"
        liste_eq = par_console.get(s["host_id"], []) if nb_sites[s["host_id"]] == 1 else []
        # Hors ligne d'abord, puis par nom.
        s["detail"] = sorted(liste_eq, key=lambda e: (e["en_ligne"], e["nom"].lower()))
    return sites


def _generique(nom):
    return (nom or "").strip().lower() in ("", "default", "site sans nom")


def code_client(s):
    """Code client trouvé dans le nom du site ou de sa console, ou ''."""
    for texte in (s.get("nom"), s.get("nom_interne"), s.get("console")):
        m = CODE_CLIENT.search(texte or "")
        if m:
            return m.group(0).upper()
    return ""


def etat(s):
    """(ton de pastille, texte) pour un site."""
    if s.get("hors_ligne") or s.get("incidents_internet") or s.get("alertes_critiques"):
        morceaux = []
        if s.get("hors_ligne"):
            n = s["hors_ligne"]
            morceaux.append((_("%(n)s hors ligne") % {"n": n}))
        if s.get("incidents_internet"):
            morceaux.append(_("Internet perturbé"))
        if s.get("alertes_critiques"):
            morceaux.append(_("alerte critique"))
        return ("alerte", ", ".join(morceaux).capitalize())
    if s.get("mises_a_jour"):
        return ("attention", _("Mise à jour en attente"))
    return ("ok", _("Tout est en ligne"))


def lien_console(s):
    """Adresse du site dans l'interface UniFi (unifi.ui.com)."""
    return f"https://unifi.ui.com/consoles/{s['host_id']}/network/{s.get('nom_interne') or 'default'}/dashboard"
