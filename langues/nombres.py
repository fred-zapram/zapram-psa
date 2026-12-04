"""Nombres, montants et dates relatives écrits dans la langue active."""
from decimal import ROUND_HALF_EVEN, Decimal, InvalidOperation

from django.utils import numberformat, timezone, translation
from django.utils.formats import date_format, get_format
from django.utils.translation import gettext as _, ngettext

from .catalogue import langue
from .devises import devise_principale, symbole


def _decimal(valeur):
    try:
        return Decimal(valeur)
    except (InvalidOperation, TypeError, ValueError):
        return None


def nombre(valeur, decimales=None, grouper=True):
    """12345.5 → « 12 345,5 » en français, « 12,345.5 » en anglais. decimales=None : sans zéros
    inutiles ; grouper=False : sans séparateur des milliers (« 1234,5 »)."""
    v = _decimal(valeur)
    if v is None:
        return valeur
    if decimales is None:
        v = v.normalize()
        if v == v.to_integral():
            v = v.quantize(Decimal(1))
    else:  # arrondi comme f"{v:.2f}" (Django tronquerait)
        v = v.quantize(Decimal(1).scaleb(-int(decimales)), rounding=ROUND_HALF_EVEN)
    return numberformat.format(v, get_format("DECIMAL_SEPARATOR"), decimal_pos=decimales,
                               grouping=get_format("NUMBER_GROUPING") if grouper else 0,
                               thousand_sep=get_format("THOUSAND_SEPARATOR"), force_grouping=grouper)


def montant(valeur, decimales=0, devise=None):
    """12345.6 → « 12 346 € » en français, « €12,346 » en anglais. Sans devise : la devise principale
    de l'installation (langues/devises.py)."""
    v = _decimal(valeur)
    if v is None:
        return valeur
    texte = nombre(abs(v), int(decimales))
    signe = "-" if v < 0 and texte.strip("0.,\u202f\u00a0 ") else ""
    s = symbole(devise or devise_principale())
    motif = langue(translation.get_language()).motif_montant
    if motif.startswith("{s}{n}") and s[-1:].isalpha():  # « CHF 12,345 », pas « CHF12,345 »
        motif = motif.replace("{s}{n}", "{s}\u00a0{n}", 1)
    return signe + motif.format(n=texte, s=s)


def relatif(d):
    """Date → « aujourd'hui », « hier », « dans 3 j », « il y a 12 j », ou la date courte."""
    if hasattr(d, "date") and callable(d.date):
        d = timezone.localdate(d) if timezone.is_aware(d) else d.date()
    ecart = (d - timezone.localdate()).days
    if ecart == 0:
        return _("aujourd'hui")
    if ecart == -1:
        return _("hier")
    if ecart == 1:
        return _("demain")
    if -30 < ecart < 0:
        return ngettext("il y a %(n)s j", "il y a %(n)s j", -ecart) % {"n": -ecart}
    if 0 < ecart < 30:
        return ngettext("dans %(n)s j", "dans %(n)s j", ecart) % {"n": ecart}
    return date_format(d, "SHORT_DATE_FORMAT")
