"""Partage réseau SMB (NAS Synology, QNAP, serveur Windows) : SMB 2/3 avec la bibliothèque smbprotocol.

Accès : nom ou adresse du NAS (SMB_SERVEUR), dossier partagé (SMB_PARTAGE), compte (SMB_UTILISATEUR,
au besoin « DOMAINE\\compte ») et son mot de passe (SMB_MOT_DE_PASSE, secret). Le PSA doit joindre le
NAS sur le port 445 (SMB_PORT) : même réseau local, VPN ou tunnel. Chiffrement SMB 3 exigé par défaut
(SMB_CHIFFREMENT=0 pour un NAS qui ne le propose pas). SMB_DOSSIER place la racine des clients dans
un sous-dossier du partage (vide : racine du partage).
"""
import stat

from django.conf import settings
from django.utils.deconstruct import deconstructible

from .api import StockageAPI
from django.utils.translation import gettext as _, gettext_lazy


@deconstructible
class SMBStorage(StockageAPI):
    nom_serveur = gettext_lazy("Partage SMB")

    def __init__(self, serveur=None, partage=None, utilisateur=None, mot_de_passe=None, dossier=None, port=None,
                 chiffrement=None, timeout=60):
        super().__init__(settings.SMB_DOSSIER if dossier is None else dossier, timeout)
        self.serveur = serveur or settings.SMB_SERVEUR
        self.partage = (partage or settings.SMB_PARTAGE).strip("/\\")
        self.utilisateur = utilisateur or settings.SMB_UTILISATEUR
        self.mot_de_passe = mot_de_passe or settings.SMB_MOT_DE_PASSE
        self.port = int(port or settings.SMB_PORT)
        self.chiffrement = settings.SMB_CHIFFREMENT if chiffrement is None else chiffrement

    @property
    def smbclient(self):
        import smbclient
        smbclient.register_session(self.serveur, username=self.utilisateur, password=self.mot_de_passe,
                                   port=self.port, encrypt=self.chiffrement, connection_timeout=self.timeout)
        return smbclient

    def unc(self, chemin):
        bas = "\\".join(p for p in chemin.strip("/").split("/") if p)
        return f"\\\\{self.serveur}\\{self.partage}" + (f"\\{bas}" if bas else "")

    def ecrire(self, chemin, octets):
        with self.smbclient.open_file(self.unc(chemin), mode="wb") as f:
            f.write(octets)

    def lire(self, chemin):
        with self.smbclient.open_file(self.unc(chemin), mode="rb") as f:
            return f.read()

    def infos(self, chemin):
        try:
            s = self.smbclient.stat(self.unc(chemin))
        except FileNotFoundError:
            return None
        return {"dossier": stat.S_ISDIR(s.st_mode), "taille": int(s.st_size or 0)}

    def supprimer(self, chemin):
        client = self.smbclient
        try:
            if stat.S_ISDIR(client.stat(self.unc(chemin)).st_mode):
                client.rmdir(self.unc(chemin))
            else:
                client.remove(self.unc(chemin))
        except FileNotFoundError:
            pass

    def renommer(self, source, destination):
        self.smbclient.rename(self.unc(source), self.unc(destination))

    def creer_dossier(self, chemin):
        self.smbclient.makedirs(self.unc(chemin), exist_ok=True)

    def tester_acces(self):
        self.smbclient.listdir(self.unc(""))
        return (_("Connecté au partage %(unc)s (%(utilisateur)s).") % {"unc": self.unc(''), "utilisateur": self.utilisateur})
