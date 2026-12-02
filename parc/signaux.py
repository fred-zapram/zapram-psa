"""Après chaque synchronisation réussie d'un outil qui remonte des appareils, le parc est consolidé."""
from .sources import LECTEURS


def apres_synchro(sender, instance, created, **kwargs):
    journal = instance
    if created or journal.fin is None or journal.action == "test" or journal.statut not in ("ok", "partiel"):
        return
    if journal.integration.code not in LECTEURS:
        return
    from .services import consolider_sans_echec
    consolider_sans_echec()
