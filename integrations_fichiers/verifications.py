"""Vérification au démarrage (manage.py check) : serveur de fichiers connu et réglé."""
import os

from django.conf import settings
from django.core import checks

import fichiers


def verifier_serveur_fichiers(app_configs=None, **kwargs):
    code = fichiers.code_serveur()
    if code == fichiers.LOCAL:
        if getattr(settings, "SERVEUR_FICHIERS", "") == fichiers.LOCAL or settings.DEBUG:
            return []
        return [checks.Warning(
            "Aucun serveur de fichiers : les fichiers des clients restent sur ce serveur (MEDIA_ROOT).",
            hint="Choisir SERVEUR_FICHIERS=" + "|".join(fichiers.FOURNISSEURS) + " (ou local pour confirmer).",
            id="fichiers.W001")]
    f = fichiers.FOURNISSEURS.get(code)
    if f is None:
        return [checks.Error(f"SERVEUR_FICHIERS={code} inconnu.",
                             hint="Valeurs possibles : " + ", ".join([*fichiers.FOURNISSEURS, fichiers.LOCAL]) + ".",
                             id="fichiers.E001")]
    manquent = [v for v in f.variables if not getattr(settings, v, "") and not os.environ.get(v)]
    manquent += [v for v in f.secrets if not getattr(settings, v, "") and not os.environ.get(v)]
    if manquent:
        return [checks.Error(f"Serveur de fichiers {f.nom} : variable(s) manquante(s) " + ", ".join(manquent) + ".",
                             hint="Voir docs/configuration.md, section « Serveur de fichiers ».", id="fichiers.E002")]
    return []
