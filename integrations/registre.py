"""Registre des connecteurs : chaque connecteur s'y déclare avec @enregistrer.

Les connecteurs vivent dans une app Django par logiciel, nommée integrations_<code>/ à la racine du
dépôt (ajoutée toute seule à INSTALLED_APPS, voir config/settings.py), avec un fichier connecteur.py
importé au démarrage. Rien à modifier dans l'app « integrations » pour ajouter un connecteur.
"""
import re
from django.utils.translation import gettext as _

_CONNECTEURS = {}


def enregistrer(classe):
    """Décorateur : ajoute la classe au registre. Le code doit être unique."""
    if not re.fullmatch(r"[a-z][a-z0-9_]*", classe.code or ""):
        raise ValueError((_("Code de connecteur invalide : %(code)s") % {"code": repr(classe.code)}))
    if not classe.nom:
        raise ValueError((_("Le connecteur %(code)s n'a pas de nom") % {"code": classe.code}))
    autre = _CONNECTEURS.get(classe.code)
    if autre is not None and autre.__qualname__ != classe.__qualname__:
        raise ValueError((_("Deux connecteurs portent le code %(code)s") % {"code": classe.code}))
    _CONNECTEURS[classe.code] = classe
    return classe


def classes():
    """Classes enregistrées, triées par catégorie puis nom."""
    return sorted(_CONNECTEURS.values(), key=lambda c: (c.categorie.lower(), c.nom.lower()))


def classe(code):
    return _CONNECTEURS.get(code)


def connecteur(code):
    """Instance du connecteur (actif ou non), ou None s'il n'existe pas."""
    c = _CONNECTEURS.get(code)
    return c() if c else None


def est_actif(code):
    """L'interrupteur du connecteur est-il sur « activé » ? Faux si le connecteur n'existe pas."""
    if code not in _CONNECTEURS:
        return False
    from .models import Integration
    return Integration.objects.filter(code=code, active=True).exists()


def actif(code):
    """Instance du connecteur s'il est activé, sinon None. Usage : `if (p := actif("pennylane")): …`"""
    if code not in _CONNECTEURS:
        return None
    from .models import Integration
    ligne = Integration.objects.filter(code=code, active=True).first()
    return _CONNECTEURS[code](ligne) if ligne else None


def actifs():
    """Instances des connecteurs activés."""
    from .models import Integration
    lignes = {i.code: i for i in Integration.objects.filter(active=True, code__in=list(_CONNECTEURS))}
    return [c(lignes[c.code]) for c in classes() if c.code in lignes]
