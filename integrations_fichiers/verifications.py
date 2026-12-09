"""Vérification au démarrage (manage.py check) : serveur de fichiers connu et réglé."""
from django.conf import settings
from django.core import checks

import fichiers
from django.utils.translation import gettext as _


def verifier_serveur_fichiers(app_configs=None, **kwargs):
    code = fichiers.code_serveur()
    if code == fichiers.LOCAL:
        if getattr(settings, "SERVEUR_FICHIERS", "") == fichiers.LOCAL or settings.DEBUG:
            return []
        return [checks.Warning(
            _("Aucun serveur de fichiers : les fichiers des clients restent sur ce serveur (MEDIA_ROOT)."),
            hint=_("Choisir SERVEUR_FICHIERS=%(valeurs)s (ou local pour confirmer).")
            % {"valeurs": "|".join(fichiers.FOURNISSEURS)},
            id="fichiers.W001")]
    f = fichiers.FOURNISSEURS.get(code)
    if f is None:
        return [checks.Error((_("SERVEUR_FICHIERS=%(code)s inconnu.") % {"code": code}),
                             hint=_("Valeurs possibles : %(valeurs)s.") % {"valeurs": ", ".join([*fichiers.FOURNISSEURS, fichiers.LOCAL])},
                             id="fichiers.E001")]
    manquent = fichiers.variables_manquantes(f)
    if manquent:
        return [checks.Error(_("Serveur de fichiers %(nom)s : variable(s) manquante(s) %(variables)s.")
                             % {"nom": f.nom, "variables": ", ".join(manquent)},
                             hint=_("Voir docs/configuration.md, section « Serveur de fichiers »."), id="fichiers.E002")]
    return []
