"""Heures ouvrées du support, pour le calcul des échéances SLA.

Par défaut du lundi au vendredi, de 9 h à 18 h (heure de Paris), hors jours
fériés français. Réglable par SUPPORT_JOURS_OUVRES et SUPPORT_HORAIRES.
"""
from datetime import date, datetime, time, timedelta
from functools import lru_cache
from zoneinfo import ZoneInfo

from django.conf import settings
from django.utils import timezone
from django.utils.translation import gettext as _


def paques(annee):
    """Dimanche de Pâques (algorithme de Meeus/Jones/Butcher)."""
    a, b, c = annee % 19, annee // 100, annee % 100
    d, e = b // 4, b % 4
    f = (b + 8) // 25
    g = (b - f + 1) // 3
    h = (19 * a + b - d - g + 15) % 30
    i, k = c // 4, c % 4
    l = (32 + 2 * e + 2 * i - h - k) % 7
    m = (a + 11 * h + 22 * l) // 451
    mois = (h + l - 7 * m + 114) // 31
    jour = ((h + l - 7 * m + 114) % 31) + 1
    return date(annee, mois, jour)


@lru_cache(maxsize=32)
def jours_feries(annee):
    p = paques(annee)
    return frozenset({
        date(annee, 1, 1), p + timedelta(days=1), date(annee, 5, 1), date(annee, 5, 8),
        p + timedelta(days=39), p + timedelta(days=50), date(annee, 7, 14), date(annee, 8, 15),
        date(annee, 11, 1), date(annee, 11, 11), date(annee, 12, 25),
    })


def _zone():
    return ZoneInfo(settings.TIME_ZONE)




def est_ouvre(jour):
    return jour.weekday() in settings.SUPPORT_JOURS_OUVRES and jour not in jours_feries(jour.year)


def _creneau(jour):
    """(début, fin) aware du jour ouvré donné."""
    debut, fin = settings.SUPPORT_HORAIRES  # heures entières, fin possible à 24
    z = _zone()
    ouverture = datetime.combine(jour, time(debut), z)
    fermeture = datetime.combine(jour + timedelta(days=fin // 24), time(fin % 24), z)
    return ouverture, fermeture


def ajouter(debut, duree):
    """Instant atteint après `duree` d'heures ouvrées à partir de `debut`."""
    courant = timezone.localtime(debut, _zone())
    reste = duree
    jour = courant.date()
    for _x in range(3660):  # garde-fou : 10 ans
        if est_ouvre(jour):
            ouv, ferm = _creneau(jour)
            depart = max(courant, ouv)
            if depart < ferm:
                dispo = ferm - depart
                if reste <= dispo:
                    return depart + reste
                reste -= dispo
        jour += timedelta(days=1)
        courant = datetime.combine(jour, time(0), _zone())
    raise ValueError(_("Durée trop longue pour les heures ouvrées."))


def duree_entre(debut, fin):
    """Temps ouvré écoulé entre deux instants."""
    if fin <= debut:
        return timedelta(0)
    a, b = timezone.localtime(debut, _zone()), timezone.localtime(fin, _zone())
    total = timedelta(0)
    jour = a.date()
    while jour <= b.date():
        if est_ouvre(jour):
            ouv, ferm = _creneau(jour)
            s, e = max(a, ouv), min(b, ferm)
            if e > s:
                total += e - s
        jour += timedelta(days=1)
    return total
