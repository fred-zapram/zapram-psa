"""Logiciels de prise en main branchés par la Marketplace : RustDesk, TeamViewer, AnyDesk.

Chaque logiciel est un connecteur (integrations_<code>) qui hérite de ConnecteurDistance. Ils partagent
la liste des postes (prise_en_main.Poste), l'écran /support/postes/ et UN SEUL panneau « Prise en main »
sur le ticket et sur la fiche client, porté par le premier logiciel activé.
"""
from integrations.base import Champ, Connecteur

from .models import OUTILS
from django.utils.translation import gettext as _, gettext_lazy


def actifs():
    """Connecteurs de prise en main activés, dans l'ordre de OUTILS."""
    from integrations.registre import actifs as tous_actifs
    par_code = {c.code: c for c in tous_actifs() if isinstance(c, ConnecteurDistance)}
    return [par_code[code] for code, _ in OUTILS if code in par_code]


def actif(code):
    return next((c for c in actifs() if c.code == code), None)


class ConnecteurDistance(Connecteur):
    """Base d'un logiciel de prise en main : lien qui ouvre le logiciel de l'agent, sans mot de passe."""
    categorie = gettext_lazy("Prise en main à distance")
    icone = "distance"
    module = "support"
    format_lien = ""          # ex. "rustdesk://connection/new/{id}"
    prefixes_lien = ()        # débuts de lien acceptés si le format est modifié dans les réglages
    aide_id = gettext_lazy("Le numéro affiché sous « ID » dans la fenêtre du logiciel.")
    menu = ((gettext_lazy("Postes"), "postes_distance"),)
    panneau_client = "prise_en_main/panneau_client.html"
    panneau_ticket = "prise_en_main/panneau_ticket.html"

    champs_communs = (
        Champ("portail", gettext_lazy("Demander l'ID dans « Signaler un incident » du portail"), type="case", defaut=True),
        Champ("chrono", gettext_lazy("Lancer le chrono à la prise en main (case cochée par défaut)"), type="case", defaut=True),
    )

    def champ_format(self):
        return Champ("format_lien", _("Format du lien"), defaut=self.format_lien,
                     aide=gettext_lazy("{id} est remplacé par l'ID du poste. À ne changer que si votre version du logiciel "
                          "attend un autre format."))

    def lien(self, identifiant):
        modele = (self.reglage("format_lien") or self.format_lien).strip()
        if "{id}" not in modele or not modele.lower().startswith(self.prefixes_lien):
            modele = self.format_lien
        return modele.replace("{id}", identifiant)

    def telechargement(self):
        return self.reglage("url_telechargement") or ""

    def reglages_portail(self):
        """(libellé, valeur) à recopier par le client dans son logiciel, affichés sur le portail."""
        return ()

    def tester_connexion(self):
        return ((_("Rien à joindre : le PSA ouvre %(nom)s sur le poste de l'agent. Vérifiez que %(nom2)s y est installé.") % {"nom": self.nom, "nom2": self.nom}))

    # Un seul panneau pour tous les logiciels : seul le premier activé l'affiche.
    def _porte_le_panneau(self):
        premiers = actifs()
        return bool(premiers) and premiers[0].code == self.code

    def contexte_client(self, client, request):
        if not self._porte_le_panneau():
            return None
        from .forms import PosteForm
        postes = list(client.postes_distance.select_related("contact"))
        return {"postes": postes, "form": PosteForm(client=client, prefix="distance"), "outils": actifs()}

    def contexte_ticket(self, ticket, request):
        if not self._porte_le_panneau():
            return None
        from chrono import services as chrono_services

        from .services import ouverture_en_attente, postes_du_ticket
        chrono = chrono_services.chrono_de(request.user, ticket)
        outils = actifs()
        return {
            "postes": [p for p in postes_du_ticket(ticket) if p.outil in {o.code for o in outils}],
            "outils": outils,
            "ouvrir": ouverture_en_attente(request, ticket),
            "chrono_en_marche": bool(chrono and chrono.en_marche),
            "chrono_par_defaut": bool(self.reglage("chrono")),
            "peut_enregistrer": bool(ticket.client_id),
        }
