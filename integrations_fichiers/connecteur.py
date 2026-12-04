"""Serveurs de fichiers dans Réglages › Intégrations : une carte par fournisseur (paquet `fichiers`).

Le serveur se choisit à l'installation (SERVEUR_FICHIERS) et ses accès sont des variables
d'environnement : la carte ne garde rien en base. Elle montre quel fournisseur est en service,
quelles variables sont présentes, et teste la connexion. À chaque `migrate`, l'interrupteur de la
carte du fournisseur choisi est mis sur « activé », celui des autres sur « désactivé ».
"""
from django.conf import settings

import fichiers
from integrations.base import Connecteur, ErreurConnecteur, Secret
from integrations.registre import enregistrer
from django.utils.text import format_lazy
from django.utils.translation import gettext, gettext_lazy as _


LIBELLES = {
    "NEXTCLOUD_MOT_DE_PASSE": _("Mot de passe d'application"), "KDRIVE_MOT_DE_PASSE": _("Mot de passe d'application"),
    "DROPBOX_SECRET_APP": _("Secret de l'application"), "DROPBOX_JETON_RENOUVELLEMENT": _("Jeton de renouvellement"),
    "SMB_MOT_DE_PASSE": _("Mot de passe du compte"), "GOOGLE_DRIVE_CLE_JSON": _("Clé JSON du compte de service"),
    "ONEDRIVE_SECRET_CLIENT": _("Secret client"),
}


class ServeurFichiers(Connecteur):
    fournisseur = ""  # code dans fichiers.FOURNISSEURS
    categorie = _("Serveur de fichiers")
    theme = "fichiers"
    icone = "dossier"

    @property
    def f(self):
        return fichiers.FOURNISSEURS[self.fournisseur]

    @property
    def choisi(self):
        return fichiers.code_serveur() == self.fournisseur

    def manquants(self):
        if not self.choisi:
            return [gettext("le choix de %(nom)s à l'installation (SERVEUR_FICHIERS=%(code)s)")
                    % {"nom": self.nom, "code": self.fournisseur}]
        secrets = {s.variable for s in self.secrets}
        return [v for v in fichiers.variables_manquantes(self.f) if v not in secrets] + super().manquants()

    def tester_connexion(self):
        if not self.choisi:
            raise ErreurConnecteur(gettext("%(nom)s n'est pas le serveur de fichiers de cette installation "
                                           "(SERVEUR_FICHIERS=%(code)s).")
                                   % {"nom": self.nom, "code": fichiers.code_serveur()})
        try:
            stockage = fichiers.stockage()
            return stockage.tester(settings.NEXTCLOUD_RACINE_CLIENTS)
        except (ConnectionError, OSError, ValueError) as e:
            raise ErreurConnecteur(str(e)) from e


def _classe(f):
    un_parmi = (format_lazy(_("{a} ou {b}"), a=", ".join(f.un_parmi[:-1]), b=f.un_parmi[-1]),) if f.un_parmi else ()
    variables = format_lazy(", ".join(["{}"] * len(f.variables + f.secrets + un_parmi)),
                            *(f.variables + f.secrets + un_parmi))
    facultatives = ", ".join(f.facultatives)
    attributs = {
        "code": f"fichiers_{f.code}", "fournisseur": f.code, "nom": f.nom, "editeur": f.editeur, "site": f.site,
        "description": format_lazy(_("Dossiers des clients (pièces jointes, annexes des devis, PDF signés, "
                                     "documentation) rangés sur {nom}."), nom=f.nom),
        "aide": format_lazy(
            _("Option choisie à l'installation : SERVEUR_FICHIERS={code}, puis redémarrage. Accès : {variables}. "
              "{aide} L'interrupteur suit ce choix à chaque mise à jour (migrate) : il ne change pas le serveur "
              "utilisé.") if not facultatives else
            _("Option choisie à l'installation : SERVEUR_FICHIERS={code}, puis redémarrage. Accès : {variables} ; "
              "facultatif : {facultatives}. {aide} L'interrupteur suit ce choix à chaque mise à jour (migrate) : il "
              "ne change pas le serveur utilisé."),
            code=f.code, variables=variables, facultatives=facultatives, aide=f.aide),
        "secrets": tuple(Secret(v.removeprefix(f.code.upper() + "_").lower(), LIBELLES.get(v, v), variable=v)
                         for v in f.secrets),
        "__module__": __name__,
    }
    return enregistrer(type(f"Fichiers{f.code.capitalize()}", (ServeurFichiers,), attributs))


CONNECTEURS = {code: _classe(f) for code, f in fichiers.FOURNISSEURS.items()}


def aligner_interrupteurs(**kwargs):
    """Après migrate : seule la carte du serveur choisi à l'installation est activée."""
    from integrations.models import Integration
    choisi = fichiers.code_serveur()
    for code, classe in CONNECTEURS.items():
        Integration.objects.update_or_create(code=classe.code, defaults={"active": code == choisi})
