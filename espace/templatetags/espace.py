"""Petits outils de gabarit : montants, pastilles, icônes, dates relatives."""
from django import template
from django.utils.html import format_html
from django.utils.translation import get_language
from django.utils.safestring import mark_safe

from langues import nombres

register = template.Library()


@register.filter
def euros(valeur, decimales=0):
    """Montant dans la devise principale de l'installation, au format de la langue active :
    12345.6 → « 12 346 € » en français, « €12,346 » en anglais, « $12,346 » si la devise est l'USD.
    Le nom est resté « euros » : les gabarits l'emploient partout."""
    if valeur in (None, ""):
        return "—"
    return nombres.montant(valeur, decimales)


@register.filter
def en_devise(valeur, devise):
    """Montant dans une devise donnée (prix d'un fournisseur, commande en USD), deux décimales :
    {{ prix|en_devise:offre.devise }} → « 1 234,50 $ » en français, « $1,234.50 » en anglais."""
    if valeur in (None, ""):
        return "—"
    return nombres.montant(valeur, 2, devise or None)


@register.filter
def nombre(valeur):
    if valeur in (None, ""):
        return "—"
    return nombres.nombre(valeur, grouper=False)


@register.filter
def pluriel(n, suffixe="s"):
    """Suffixe du pluriel selon la langue active : en français à partir de 2 (« 0 affaire »,
    « 2 affaires »), en anglais dès que n ≠ 1 (« 0 devices »). Pour une phrase entière, préférer
    {% blocktranslate count %}."""
    try:
        n = float(n)
    except (TypeError, ValueError):
        return ""
    if (get_language() or "fr").startswith("fr"):
        return suffixe if n >= 2 else ""
    return suffixe if n != 1 else ""


@register.filter
def initiales(texte):
    mots = [m for m in str(texte or "").replace("-", " ").split() if m[:1].isalnum()]
    return ("".join(m[0] for m in mots[:2]) or "?").upper()


@register.filter
def personne(u):
    if not u:
        return "—"
    return u.get_full_name() or u.username


TONS = {
    # clients
    "suspect": "neutre", "prospect": "info", "client": "ok", "ancien": "neutre",
    # pistes
    "nouvelle": "info", "contactee": "attention", "qualifiee": "ok", "ecartee": "neutre",
    # propositions
    "brouillon": "neutre", "envoyee": "info", "acceptee": "ok", "refusee": "alerte",
    # étapes
    "en_cours": "info", "gagnee": "ok", "perdue": "alerte",
    # types
    "pro": "marque", "part": "ciel",
}


@register.simple_tag
def pastille(code, libelle):
    return format_html('<span class="pastille pastille--{}">{}</span>', TONS.get(code, "neutre"), libelle)


@register.filter
def relatif(d):
    """Date → « aujourd'hui », « hier », « dans 3 j », « il y a 12 j » ou la date (langue active)."""
    if not d:
        return "—"
    return nombres.relatif(d)


# Icônes au trait (24 × 24, contour 1,75), dessinées pour le CRM.
ICONES = {
    "accueil": '<path d="M3 10.5 12 3l9 7.5"/><path d="M5 9.5V21h14V9.5"/><path d="M9.5 21v-6h5v6"/>',
    "pipeline": '<rect x="3" y="4" width="5" height="16" rx="1.5"/><rect x="10" y="4" width="5" height="11" rx="1.5"/><rect x="17" y="4" width="4" height="7" rx="1.5"/>',
    "pistes": '<path d="M3 5h18l-7 8v6l-4 2v-8z"/>',
    "propositions": '<path d="M7 3h7l5 5v13H7z"/><path d="M14 3v5h5"/><path d="M10 13h6M10 17h6"/>',
    "relances": '<circle cx="12" cy="13" r="8"/><path d="M12 9v4l2.5 2.5"/><path d="M5 3 2 6M19 3l3 3"/>',
    "clients": '<path d="M4 21V5a2 2 0 0 1 2-2h8a2 2 0 0 1 2 2v16"/><path d="M16 9h2a2 2 0 0 1 2 2v10"/><path d="M8 7h4M8 11h4M8 15h4"/><path d="M2 21h20"/>',
    "contacts": '<circle cx="9" cy="8" r="4"/><path d="M2 21a7 7 0 0 1 14 0"/><path d="M16 4a4 4 0 0 1 0 8M22 21a7 7 0 0 0-4-6.3"/>',
    "contrats": '<path d="M6 3h12v18l-3-2-3 2-3-2-3 2z"/><path d="M9 8h6M9 12h6"/>',
    "deplacements": '<path d="M5 17h-1a1 1 0 0 1-1-1v-4l2-5h10l3 5h2a1 1 0 0 1 1 1v3a1 1 0 0 1-1 1h-1"/><circle cx="7.5" cy="17.5" r="2"/><circle cx="16.5" cy="17.5" r="2"/><path d="M9.5 17.5h5M3 12h15"/>',
    "recherche": '<circle cx="11" cy="11" r="7"/><path d="m20 20-4-4"/>',
    "plus": '<path d="M12 5v14M5 12h14"/>',
    "crayon": '<path d="M4 20h4L19 9l-4-4L4 16z"/><path d="m13.5 6.5 4 4"/>',
    "telephone": '<path d="M5 3h4l2 5-2.5 1.5a11 11 0 0 0 6 6L16 13l5 2v4a2 2 0 0 1-2 2A16 16 0 0 1 3 5a2 2 0 0 1 2-2"/>',
    "mail": '<rect x="3" y="5" width="18" height="14" rx="2"/><path d="m3 7 9 6 9-6"/>',
    "rdv": '<rect x="3" y="5" width="18" height="16" rx="2"/><path d="M3 10h18M8 3v4M16 3v4"/>',
    "tache": '<rect x="4" y="4" width="16" height="16" rx="3"/><path d="m8.5 12 2.5 2.5 4.5-5"/>',
    "appel": '<path d="M5 3h4l2 5-2.5 1.5a11 11 0 0 0 6 6L16 13l5 2v4a2 2 0 0 1-2 2A16 16 0 0 1 3 5a2 2 0 0 1 2-2"/>',
    "visite": '<path d="M12 21s7-6.2 7-11.5A7 7 0 0 0 5 9.5C5 14.8 12 21 12 21z"/><circle cx="12" cy="9.5" r="2.5"/>',
    "decision": '<path d="M12 3v18M5 7h14"/><path d="m5 7-3 7h6zM19 7l-3 7h6z"/>',
    "autre": '<circle cx="12" cy="12" r="1.5"/><circle cx="5" cy="12" r="1.5"/><circle cx="19" cy="12" r="1.5"/>',
    "affaire": '<path d="M3 8h18v12H3z"/><path d="M8 8V5a1 1 0 0 1 1-1h6a1 1 0 0 1 1 1v3"/><path d="M3 13h18"/>',
    "gagnee": '<path d="M7 4h10v5a5 5 0 0 1-10 0z"/><path d="M7 6H4a3 3 0 0 0 3 4M17 6h3a3 3 0 0 1-3 4"/><path d="M12 14v4M8 21h8"/>',
    "perdue": '<circle cx="12" cy="12" r="9"/><path d="m9 9 6 6M15 9l-6 6"/>',
    "proposition": '<path d="M7 3h7l5 5v13H7z"/><path d="M14 3v5h5"/>',
    "contrat": '<path d="M6 3h12v18l-3-2-3 2-3-2-3 2z"/><path d="M9 8h6M9 12h6"/>',
    "dossier": '<path d="M3 6a2 2 0 0 1 2-2h4l2 2h8a2 2 0 0 1 2 2v10a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2z"/>',
    "lieu": '<path d="M12 21s7-6.2 7-11.5A7 7 0 0 0 5 9.5C5 14.8 12 21 12 21z"/><circle cx="12" cy="9.5" r="2.5"/>',
    "sortie": '<path d="M15 4h3a2 2 0 0 1 2 2v12a2 2 0 0 1-2 2h-3"/><path d="M10 16l-4-4 4-4M6 12h10"/>',
    "reglages": '<circle cx="12" cy="12" r="3"/><path d="M12 2v3M12 19v3M4.9 4.9l2.1 2.1M17 17l2.1 2.1M2 12h3M19 12h3M4.9 19.1 7 17M17 7l2.1-2.1"/>',
    "lune": '<path d="M20 14.5A8 8 0 0 1 9.5 4 8 8 0 1 0 20 14.5z"/>',
    "etoile": '<path d="m12 3 2.8 5.7 6.2.9-4.5 4.4 1.1 6.2L12 17.3 6.4 20.2l1.1-6.2L3 9.6l6.2-.9z"/>',
    "fleche": '<path d="M5 12h14M13 6l6 6-6 6"/>',
    "monter": '<path d="M12 19V5M6 11l6-6 6 6"/>',
    "retour": '<path d="M19 12H5M11 18l-6-6 6-6"/>',
    "coche": '<path d="m5 12.5 4.5 4.5L19 7.5"/>',
    "alerte": '<path d="M12 3 2 20h20z"/><path d="M12 10v4M12 17h.01"/>',
    "sommeil": '<path d="M4 8h5l-5 6h5"/><path d="M13 4h4l-4 5h4"/><path d="M14 16h6l-6 5h6" transform="scale(.8) translate(4 3)"/>',
    "imprimer": '<path d="M6 9V3h12v6"/><rect x="3" y="9" width="18" height="8" rx="2"/><path d="M7 14h10v7H7z"/>',
    "copie": '<rect x="8" y="8" width="12" height="12" rx="2"/><path d="M16 8V5a1 1 0 0 0-1-1H5a1 1 0 0 0-1 1v10a1 1 0 0 0 1 1h3"/>',
    "actualiser": '<path d="M20 11a8 8 0 0 0-14.5-4.5L4 8"/><path d="M4 4v4h4"/><path d="M4 13a8 8 0 0 0 14.5 4.5L20 16"/><path d="M20 20v-4h-4"/>',
    "chevron": '<path d="m6 9 6 6 6-6"/>',
    "menu": '<path d="M4 7h16M4 12h16M4 17h16"/>',
    "ordinateur": '<rect x="4" y="4" width="16" height="11" rx="1.5"/><path d="M2 19h20M9 15l-.5 4M15 15l.5 4"/>',
    "cadenas": '<rect x="4.5" y="10.5" width="15" height="10.5" rx="2"/><path d="M8 10.5V7a4 4 0 0 1 8 0v3.5"/><path d="M12 15v2"/>',
    "replier": '<rect x="3" y="4" width="18" height="16" rx="2"/><path d="M9 4v16"/><path d="m16 10-2 2 2 2"/>',
    "deplier": '<rect x="3" y="4" width="18" height="16" rx="2"/><path d="M9 4v16"/><path d="m14 10 2 2-2 2"/>',
    "importer": '<path d="M12 3v12M7 10l5 5 5-5"/><path d="M4 15v4a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2v-4"/>',
    "tableur": '<rect x="3" y="4" width="18" height="16" rx="2"/><path d="M3 9h18M3 14h18M9 4v16"/>',
    "documentation": '<path d="M5 4a1 1 0 0 1 1-1h11l2 2v15a1 1 0 0 1-1 1H6a1 1 0 0 1-1-1z"/><rect x="9" y="11" width="6" height="5" rx="1"/><path d="M10.5 11V9.5a1.5 1.5 0 0 1 3 0V11"/>',
}


@register.simple_tag
def icone(nom, taille=18, classe=""):
    trace = ICONES.get(nom, ICONES["autre"])
    return mark_safe(
        f'<svg class="icone {classe}" width="{int(taille)}" height="{int(taille)}" viewBox="0 0 24 24" '
        f'fill="none" stroke="currentColor" stroke-width="1.75" stroke-linecap="round" '
        f'stroke-linejoin="round" aria-hidden="true" focusable="false">{trace}</svg>')
