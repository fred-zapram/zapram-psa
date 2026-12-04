"""Stockage des pièces jointes du support dans le dossier du client, sur le serveur de fichiers.

Chemin : <dossier du client>/Espace client/Support/ASK-0001/<fichier>, à part des documents
internes. Le serveur de fichiers (Nextcloud, kDrive… ou le dossier local pour les essais) se
choisit à l'installation : voir le paquet `fichiers`.
"""
from django.conf import settings
from django.utils.text import get_valid_filename

import fichiers
from fichiers.nextcloud import NextcloudStorage, chemin_du_compte  # noqa: F401 (anciens imports)


def chemin_piece_jointe(instance, nom_fichier):
    ticket = instance.message.ticket
    if ticket.client_id and ticket.client.dossier_nextcloud:
        base = ticket.client.dossier_nextcloud.rstrip("/")
    else:
        base = f"{settings.NEXTCLOUD_RACINE_CLIENTS}/_A QUALIFIER"
    return f"{base}/Espace client/Support/{ticket.reference}/{get_valid_filename(nom_fichier)}"


def stockage_pieces_jointes():
    """Stockage des fichiers des clients (référencé par les migrations : ne pas renommer)."""
    return fichiers.StockageChoisi()
