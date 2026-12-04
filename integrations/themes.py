"""Thématiques de la Marketplace : les connecteurs sont rangés comme le menu du PSA, par module.

Un connecteur peut forcer sa thématique (attribut `theme`) ; sinon elle découle de son module
(droits.modules), celui qui ouvre ses écrans. Ordre d'affichage = ordre de THEMES.
"""
from dataclasses import dataclass
from django.utils.translation import gettext_lazy as _


@dataclass(frozen=True)
class Theme:
    code: str
    titre: str
    description: str
    modules: tuple = ()


THEMES = (
    Theme("support", _("Support et parc informatique"),
          _("Supervision, gestion des appareils, réseau, prise en main à distance et annuaires des clients."),
          ("support", "documentation", "projet")),
    Theme("commerce", _("Commerce"), _("Signature des devis, facturation et comptabilité."), ("commercial", "commandes")),
    Theme("fichiers", _("Serveur de fichiers"),
          _("Où sont rangés les dossiers des clients : un seul serveur, choisi à l'installation (SERVEUR_FICHIERS).")),
    Theme("produits", _("Produits et services"), _("Grossistes et places de marché : catalogue, prix, commandes et abonnements."),
          ("produits",)),
    Theme("autres", _("Autres"), _("Connecteurs sans module particulier.")),
)
PAR_CODE = {t.code: t for t in THEMES}


def theme_de(connecteur):
    if connecteur.theme in PAR_CODE:
        return PAR_CODE[connecteur.theme]
    return next((t for t in THEMES if connecteur.module in t.modules), PAR_CODE["autres"])


def ranger(connecteurs):
    """[(thème, [connecteurs])] dans l'ordre de THEMES, thèmes vides omis, connecteurs par nom."""
    groupes = {t.code: [] for t in THEMES}
    for c in connecteurs:
        groupes[theme_de(c).code].append(c)
    return [(t, sorted(groupes[t.code], key=lambda c: c.nom.lower())) for t in THEMES if groupes[t.code]]
