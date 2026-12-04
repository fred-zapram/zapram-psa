"""Outils de visio branchés par la Marketplace : Nextcloud Talk, Zoom.

Chaque outil est un connecteur (integrations_<code>) qui hérite de ConnecteurVisio et sait créer une
réunion. Ils partagent UN SEUL panneau « Visio » sur le ticket, porté par le premier outil activé,
et le bouton « Visio » des rendez-vous.
"""
from integrations.base import Champ, Connecteur

from .models import OUTILS
from django.utils.translation import gettext_lazy as _


def actifs():
    """Connecteurs de visio activés ; celui marqué « proposé en premier » passe devant."""
    from integrations.registre import actifs as tous_actifs
    par_code = {c.code: c for c in tous_actifs() if isinstance(c, ConnecteurVisio)}
    liste = [par_code[code] for code, _ in OUTILS if code in par_code]
    return sorted(liste, key=lambda c: not c.reglage("par_defaut"))


def actif(code):
    return next((c for c in actifs() if c.code == code), None)


class ConnecteurVisio(Connecteur):
    categorie = _("Visioconférence")
    icone = "visio"
    module = "support"
    panneau_ticket = "visio/panneau_ticket.html"

    champs_communs = (
        Champ("par_defaut", _("Proposer cet outil en premier quand plusieurs outils de visio sont activés"), type="case"),
        Champ("envoyer", _("Envoyer le lien au client (case cochée par défaut)"), type="case", defaut=True),
    )

    def creer_reunion(self, sujet, debut=None, duree_min=None):
        """Crée la réunion chez l'outil. Renvoie (identifiant, lien d'invitation). Lève ErreurConnecteur."""
        raise NotImplementedError

    def _porte_le_panneau(self):
        premiers = actifs()
        return bool(premiers) and premiers[0].code == self.code

    def contexte_ticket(self, ticket, request):
        if not self._porte_le_panneau():
            return None
        return {"outils": actifs(), "visios": list(ticket.visios.select_related("cree_par")[:5]),
                "envoyer_par_defaut": bool(self.reglage("envoyer")), "destinataire": ticket.email_contact}
