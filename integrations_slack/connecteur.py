"""Connecteur Slack : le PSA prévient un canal des nouveaux tickets, des urgences et des escalades.

Application Slack avec un jeton de bot (xoxb-…) et le droit chat:write ; messages envoyés par
chat.postMessage. Sens unique : rien n'est lu dans Slack. Les messages ne contiennent que la référence,
le sujet et le nom du client, jamais le texte de la demande.
"""
from django.conf import settings

from integrations.base import Champ, Connecteur, ErreurConnecteur, Secret
from integrations.registre import enregistrer
from django.utils.translation import gettext_lazy as _
from django.utils.translation import gettext_lazy

URL_API = "https://slack.com/api"
CANAUX_CLIENT = ("mail", "portail")
ETIQUETTE_PANNE = "panne-generale"
PRIORITE_URGENTE = 4
DELAI = 6  # secondes : un Slack lent ne doit pas retenir l'enregistrement d'un ticket


def _propre(texte):
    """Texte sans mise en forme Slack involontaire (& < > sont les seuls caractères à échapper)."""
    return str(texte).replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")


@enregistrer
class Slack(Connecteur):
    code = "slack"
    nom = "Slack"
    editeur = "Slack"
    categorie = gettext_lazy("Messagerie d'équipe")
    theme = "support"
    description = (_("Prévient un canal Slack des nouveaux tickets, des pannes générales et des escalades "
                   "au niveau 2."))
    icone = "bulle"
    site = "https://slack.com"
    aide = (gettext_lazy("Sur api.slack.com/apps : créez une application dans votre espace Slack, donnez-lui le droit de bot "
            "chat:write, installez-la, puis invitez-la dans le canal (/invite @nom-de-l-application). Le jeton de "
            "bot (xoxb-…) va dans le coffre puis dans les secrets du serveur, jamais ici. Les messages donnent la référence, le "
            "sujet et le client du ticket, pas le texte de la demande."))
    champs = (
        Champ("canal", gettext_lazy("Canal"), obligatoire=True,
              aide=gettext_lazy("Identifiant du canal (ex. C0123ABCD, dans « Afficher les détails du canal ») ou son nom (#support).")),
        Champ("nouveaux", gettext_lazy("Nouveaux tickets arrivés par mail ou par le portail"), type="case", defaut=True),
        Champ("urgences", gettext_lazy("Pannes générales et tickets urgents, quel que soit leur canal"), type="case", defaut=True),
        Champ("escalades", gettext_lazy("Escalades au niveau 2"), type="case", defaut=True),
    )
    secrets = (Secret("jeton", gettext_lazy("Jeton de bot (xoxb-…)")),)

    def appel(self, methode, corps=None, timeout=DELAI):
        reponse = self.requete("POST", f"{URL_API}/{methode}", jeton=self.secret("jeton"), json_corps=corps or {},
                               entetes={"Content-Type": "application/json; charset=utf-8"}, timeout=timeout)
        if not reponse.get("ok"):
            raise ErreurConnecteur(self._erreur(reponse.get("error") or _("erreur inconnue")))
        return reponse

    @staticmethod
    def _erreur(code):
        connues = {
            "invalid_auth": _("jeton refusé"), "not_authed": _("jeton absent"), "token_revoked": _("jeton révoqué"),
            "channel_not_found": _("canal introuvable : vérifiez son identifiant"),
            "not_in_channel": _("l'application n'est pas dans le canal : invitez-la avec /invite"),
            "missing_scope": _("il manque le droit chat:write à l'application"),
            "is_archived": _("le canal est archivé")}
        return (_("Slack a refusé : %(get)s.") % {"get": connues.get(code, code)})

    def poster(self, texte):
        return self.appel("chat.postMessage", {
            "channel": self.reglage("canal"), "text": texte, "unfurl_links": False,
            "blocks": [{"type": "section", "text": {"type": "mrkdwn", "text": texte}}]})

    def tester_connexion(self):
        moi = self.appel("auth.test", timeout=20)
        return (_("Connecté à l'espace Slack « %(get)s » (application %(get2)s).") % {"get": moi.get('team', '?'), "get2": moi.get('user', '?')})

    # --- Évènements du PSA -----------------------------------------------------------------------
    @staticmethod
    def _ticket(ticket):
        lien = f"{settings.SUPPORT_CRM_URL.rstrip('/')}/support/{ticket.numero}/"
        qui = ticket.client.nom if ticket.client_id else (ticket.email_contact or _("client inconnu"))
        return f"<{lien}|{ticket.reference}> {_propre(ticket.sujet)} · {_propre(qui)}"

    def sur_evenement(self, nom, donnees):
        ticket = donnees.get("ticket")
        if ticket is None:
            return
        if nom == "ticket_cree":
            panne = ETIQUETTE_PANNE in ticket.liste_etiquettes
            if self.reglage("urgences") and (panne or ticket.priorite == PRIORITE_URGENTE):
                self.poster(((_(":rotating_light: *Panne générale* %(ticket)s") if panne else _(":rotating_light: *Ticket urgent* %(ticket)s")) % {"ticket": self._ticket(ticket)}))
            elif self.reglage("nouveaux") and ticket.canal in CANAUX_CLIENT:
                self.poster((_(":ticket: *Nouveau ticket* %(ticket)s") % {"ticket": self._ticket(ticket)}))
        elif nom == "ticket_escalade" and self.reglage("escalades"):
            vers = ticket.assigne
            nom_vers = (vers.get_full_name() or vers.get_username()) if vers else "personne"
            self.poster(f":arrow_up: *Escalade au niveau 2* {self._ticket(ticket)}\n"
                        f"Pour {_propre(nom_vers)} : {_propre(str(donnees.get('motif') or '')[:300])}")
