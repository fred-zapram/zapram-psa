"""Chiffrement des clés d'API saisies à l'écran (Réglages › Intégrations).

La clé de chiffrement est dérivée de DJANGO_SECRET_KEY, elle-même rangée chiffrée sur le serveur
(docs/secrets.md) : une copie de la base seule ne permet pas de relire les clés. Les anciennes
valeurs de SECRET_KEY_FALLBACKS restent acceptées pour relire après un changement de SECRET_KEY.
"""
import base64
import hashlib

from cryptography.fernet import Fernet, InvalidToken, MultiFernet
from django.conf import settings

CONTEXTE = b"zapram-psa/integrations/cles-api:"


def _fernet(secret):
    return Fernet(base64.urlsafe_b64encode(hashlib.sha256(CONTEXTE + str(secret).encode()).digest()))


def _tous():
    cles = [settings.SECRET_KEY, *getattr(settings, "SECRET_KEY_FALLBACKS", [])]
    return MultiFernet([_fernet(s) for s in cles])


def chiffrer(valeur):
    return _tous().encrypt(valeur.encode()).decode()


def dechiffrer(jeton):
    """Valeur en clair, ou '' si elle ne se relit plus (SECRET_KEY changée sans fallback)."""
    try:
        return _tous().decrypt(jeton.encode()).decode()
    except (InvalidToken, ValueError):
        return ""
