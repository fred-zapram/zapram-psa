"""Connecteur RustDesk : prise en main à distance depuis un ticket (voir prise_en_main).

Fonctionne avec le serveur RustDesk gratuit (hbbs/hbbr) comme avec la version Pro : le PSA ne parle
pas au serveur, il ouvre le client RustDesk de l'agent avec un lien rustdesk://. Aucun mot de passe
n'est stocké ni mis dans le lien.
"""
import socket

from integrations.base import Champ, ErreurConnecteur
from integrations.registre import enregistrer
from prise_en_main.outils import ConnecteurDistance

FORMAT_LIEN = "rustdesk://connection/new/{id}"


@enregistrer
class RustDesk(ConnecteurDistance):
    code = "rustdesk"
    nom = "RustDesk"
    editeur = "RustDesk (Purslane Ltd)"
    description = ("Bouton « Prendre la main » sur les tickets : ouvre RustDesk sur le poste du demandeur, "
                   "note la prise en main dans le ticket et lance le chrono. Avec votre propre serveur.")
    site = "https://rustdesk.com"
    aide = ("Indiquez l'adresse de votre serveur RustDesk (celle saisie dans RustDesk › Réglages › Réseau › "
            "Serveur d'ID) et sa clé publique (contenu du fichier id_ed25519.pub du serveur). Le test vérifie "
            "que le serveur répond sur les ports 21116 et 21117. Sur votre poste, RustDesk doit être installé et "
            "réglé sur ce serveur : le bouton « Prendre la main » l'ouvre avec le lien rustdesk://. "
            "Aucun mot de passe n'est enregistré dans le PSA.")
    format_lien = FORMAT_LIEN
    prefixes_lien = ("rustdesk://",)

    @property
    def champs(self):
        return (
            Champ("serveur", "Serveur d'ID", obligatoire=True,
                  aide="Nom ou adresse du serveur hbbs, sans https://, ex. rustdesk.example.com."),
            Champ("cle_publique", "Clé publique du serveur",
                  aide="Contenu de id_ed25519.pub. Elle n'est pas secrète : les clients la saisissent pour "
                       "se connecter à votre serveur, le portail la leur montre."),
            Champ("url_telechargement", "Lien de téléchargement pour les clients", type="url",
                  defaut="https://rustdesk.com/fr/",
                  aide="Page où vos clients téléchargent RustDesk (ou votre client déjà réglé sur votre serveur)."),
            *self.champs_communs, self.champ_format())

    def serveur(self):
        return (self.reglage("serveur") or "").strip().removeprefix("https://").removeprefix("http://").strip("/")

    def reglages_portail(self):
        valeurs = [("Serveur d'ID", self.serveur()), ("Clé", (self.reglage("cle_publique") or "").strip())]
        return tuple((libelle, v) for libelle, v in valeurs if v)

    def tester_connexion(self):
        hote = self.serveur()
        if not hote:
            raise ErreurConnecteur("Serveur d'ID non renseigné.")
        hote, _, port = hote.partition(":")
        base = int(port) if port.isdigit() else 21116
        joignables, muets = [], []
        for p, role in ((base, "ID (hbbs)"), (base + 1, "relais (hbbr)")):
            try:
                with socket.create_connection((hote, p), timeout=5):
                    joignables.append(f"{role} sur {p}")
            except OSError as e:
                muets.append(f"{role} sur {p} ({getattr(e, 'strerror', None) or e})")
        if not joignables:
            raise ErreurConnecteur(f"{hote} ne répond pas : " + ", ".join(muets) + ".")
        message = f"Serveur {hote} joignable : " + ", ".join(joignables)
        if muets:
            return False, message + ". Pas de réponse du " + ", ".join(muets) + "."
        return message + "."
