"""Évènements du PSA annoncés aux connecteurs actifs (ex. Slack qui prévient l'équipe).

    from integrations import evenements
    transaction.on_commit(lambda: evenements.publier("ticket_cree", ticket=ticket))

Chaque connecteur actif qui redéfinit `sur_evenement(nom, donnees)` est appelé. Une panne d'un
connecteur est journalisée et n'arrête jamais l'opération du PSA.

Évènements : ticket_cree (ticket), ticket_escalade (ticket, motif, auteur).
"""
import logging

from .base import Connecteur
from .registre import actifs

log = logging.getLogger("integrations")


def publier(nom, **donnees):
    try:
        connecteurs = [c for c in actifs() if type(c).sur_evenement is not Connecteur.sur_evenement]
    except Exception:  # noqa: BLE001 : base indisponible, etc.
        log.exception("Évènement %s : connecteurs illisibles", nom)
        return
    for c in connecteurs:
        try:
            c.sur_evenement(nom, donnees)
        except Exception:  # noqa: BLE001 : un connecteur en panne ne doit rien bloquer
            log.exception("Évènement %s : échec du connecteur %s", nom, c.code)
