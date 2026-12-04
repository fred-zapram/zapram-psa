"""Connecteur RustDesk : prise en main à distance depuis un ticket (voir prise_en_main).

Fonctionne avec le serveur RustDesk gratuit (hbbs/hbbr) comme avec la version Pro : le PSA ne parle
pas au serveur, il ouvre le client RustDesk de l'agent avec un lien rustdesk://. Aucun mot de passe
n'est stocké ni mis dans le lien.
"""
import socket

from integrations.base import Champ, ErreurConnecteur
from integrations.registre import enregistrer
from prise_en_main.outils import ConnecteurDistance
from django.utils.translation import gettext_lazy as _
from django.utils.translation import gettext_lazy

FORMAT_LIEN = "rustdesk://connection/new/{id}"


@enregistrer
class RustDesk(ConnecteurDistance):
    code = "rustdesk"
    nom = "RustDesk"
    editeur = gettext_lazy("RustDesk (Purslane Ltd)")
    description = (_("Bouton « Prendre la main » sur les tickets : ouvre RustDesk sur le poste du demandeur, "
                   "note la prise en main dans le ticket et lance le chrono. Avec votre propre serveur."))
    site = "https://rustdesk.com"
    aide = (gettext_lazy("Indiquez l'adresse de votre serveur RustDesk (celle saisie dans RustDesk › Réglages › Réseau › "
            "Serveur d'ID) et sa clé publique (contenu du fichier id_ed25519.pub du serveur). Le test vérifie "
            "que le serveur répond sur les ports 21116 et 21117. Sur votre poste, RustDesk doit être installé et "
            "réglé sur ce serveur : le bouton « Prendre la main » l'ouvre avec le lien rustdesk://. "
            "Aucun mot de passe n'est enregistré dans le PSA."))
    format_lien = FORMAT_LIEN
    prefixes_lien = ("rustdesk://",)

    @property
    def champs(self):
        return (
            Champ("serveur", _("Serveur d'ID"), obligatoire=True,
                  aide=_("Nom ou adresse du serveur hbbs, sans https://, ex. rustdesk.example.com.")),
            Champ("cle_publique", _("Clé publique du serveur"),
                  aide=_("Contenu de id_ed25519.pub. Elle n'est pas secrète : les clients la saisissent pour "
                       "se connecter à votre serveur, le portail la leur montre.")),
            Champ("url_telechargement", _("Lien de téléchargement pour les clients"), type="url",
                  defaut="https://rustdesk.com/fr/",
                  aide=_("Page où vos clients téléchargent RustDesk (ou votre client déjà réglé sur votre serveur).")),
            *self.champs_communs, self.champ_format())

    def serveur(self):
        return (self.reglage("serveur") or "").strip().removeprefix("https://").removeprefix("http://").strip("/")

    def reglages_portail(self):
        valeurs = [(_("Serveur d'ID"), self.serveur()), ("Clé", (self.reglage("cle_publique") or "").strip())]
        return tuple((libelle, v) for libelle, v in valeurs if v)

    def tester_connexion(self):
        hote = self.serveur()
        if not hote:
            raise ErreurConnecteur(_("Serveur d'ID non renseigné."))
        hote, _x, port = hote.partition(":")
        base = int(port) if port.isdigit() else 21116
        joignables, muets = [], []
        for p, role in ((base, _("ID (hbbs)")), (base + 1, _("relais (hbbr)"))):
            try:
                with socket.create_connection((hote, p), timeout=5):
                    joignables.append(_("%(role)s sur %(port)s") % {"role": role, "port": p})
            except OSError as e:
                muets.append((_("%(role)s sur %(port)s (%(erreur)s)") % {"role": role, "port": p, "erreur": getattr(e, 'strerror', None) or e}))
        if not joignables:
            raise ErreurConnecteur(_("%(hote)s ne répond pas : %(ports)s.") % {"hote": hote, "ports": ", ".join(muets)})
        valeurs = {"hote": hote, "ports": ", ".join(joignables), "muets": ", ".join(muets)}
        if muets:
            return False, _("Serveur %(hote)s joignable : %(ports)s. Pas de réponse du %(muets)s.") % valeurs
        return _("Serveur %(hote)s joignable : %(ports)s.") % valeurs
