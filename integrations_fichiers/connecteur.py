"""Serveurs de fichiers dans Réglages › Intégrations : une carte par fournisseur (paquet `fichiers`).

Le serveur se choisit à l'installation (SERVEUR_FICHIERS) et ses accès sont des variables
d'environnement : la carte ne garde rien en base. Elle montre quel fournisseur est en service,
quelles variables sont présentes, et teste la connexion. À chaque `migrate`, l'interrupteur de la
carte du fournisseur choisi est mis sur « activé », celui des autres sur « désactivé ».
"""
import os

from django.conf import settings

import fichiers
from integrations.base import Connecteur, ErreurConnecteur, Secret
from integrations.registre import enregistrer


class ServeurFichiers(Connecteur):
    fournisseur = ""  # code dans fichiers.FOURNISSEURS
    categorie = "Serveur de fichiers"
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
            return [f"le choix de {self.nom} à l'installation (SERVEUR_FICHIERS={self.fournisseur})"]
        return [v for v in self.f.variables if not getattr(settings, v, "") and not os.environ.get(v)] \
            + super().manquants()

    def tester_connexion(self):
        if not self.choisi:
            raise ErreurConnecteur(f"{self.nom} n'est pas le serveur de fichiers de cette installation "
                                   f"(SERVEUR_FICHIERS={fichiers.code_serveur()}).")
        try:
            stockage = fichiers.stockage()
            return stockage.tester(settings.NEXTCLOUD_RACINE_CLIENTS)
        except (ConnectionError, OSError, ValueError) as e:
            raise ErreurConnecteur(str(e)) from e


def _classe(f):
    variables = ", ".join(f.variables + f.secrets)
    facultatives = ", ".join(f.facultatives)
    attributs = {
        "code": f"fichiers_{f.code}", "fournisseur": f.code, "nom": f.nom, "editeur": f.editeur, "site": f.site,
        "description": f"Dossiers des clients (pièces jointes, annexes des devis, PDF signés, documentation) "
                       f"rangés sur {f.nom}.",
        "aide": (f"Option choisie à l'installation : SERVEUR_FICHIERS={f.code}, puis redémarrage. Accès : {variables}"
                 + (f" ; facultatif : {facultatives}" if facultatives else "") + f". {f.aide} L'interrupteur suit "
                 "ce choix à chaque mise à jour (migrate) : il ne change pas le serveur utilisé."),
        "secrets": tuple(Secret(v.split("_", 1)[1].lower(), "Mot de passe d'application" if v.endswith("MOT_DE_PASSE") else v,
                                  variable=v) for v in f.secrets),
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
