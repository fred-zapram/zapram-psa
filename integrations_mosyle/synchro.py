"""Synchronisation Mosyle → PSA : remplace la liste des appareils de chaque client relié.

- Compte de la société : une seule lecture de tous les appareils, répartis par étiquette.
- Compte dédié : une lecture par client, identifiants pris dans son coffre 1Password.
Un appareil qui n'est plus remonté par Mosyle disparaît de la fiche. Un échec ne vide rien.
"""
import logging
from datetime import datetime, timezone as tz
from decimal import Decimal, InvalidOperation

from django.db import transaction
from django.utils import timezone

from documentation import onepassword

from documentation.models import nom_coffre

from .api import ClientMosyle, ErreurMosyle, Identifiants, URL_PAR_DEFAUT
from .models import AppareilMosyle, LienMosyle
from django.utils.translation import gettext as _

log = logging.getLogger(__name__)


def identifiants_dedies(lien, url_defaut=URL_PAR_DEFAUT):
    """Identifiants du compte Mosyle du client, lus dans son coffre 1Password (jamais enregistrés)."""
    if not onepassword.actif():
        raise ErreurMosyle(_("1Password Connect n'est pas configuré : compte Mosyle dédié illisible."))
    coffre = nom_coffre(lien.client)
    try:
        coffre = lien.client.documentation.coffre
    except Exception:  # noqa: BLE001 (pas de documentation : coffre par défaut)
        pass
    try:
        c = onepassword.champs(coffre, lien.element_1password or "Mosyle API")
    except onepassword.ErreurConnect as e:
        raise ErreurMosyle(str(e)) from e
    return Identifiants(
        jeton_acces=c.get("accesstoken") or c.get("jeton d'accès") or c.get("jeton") or "",
        email=c.get("username") or c.get("email") or c.get("e-mail") or "",
        mot_de_passe=c.get("password") or c.get("mot de passe") or "",
        url=c.get("url") or url_defaut)


# --- Conversion d'un appareil Mosyle --------------------------------------------------

def _etiquettes(valeur):
    if isinstance(valeur, list):
        return [str(v).strip() for v in valeur if str(v).strip()]
    return [t.strip() for t in str(valeur or "").replace(";", ",").split(",") if t.strip()]


def _date(valeur):
    if valeur in (None, "", "0", 0):
        return None
    try:
        return datetime.fromtimestamp(int(float(valeur)), tz=tz.utc)
    except (TypeError, ValueError, OverflowError, OSError):
        pass
    try:
        d = datetime.fromisoformat(str(valeur).replace("Z", "+00:00"))
    except ValueError:
        return None
    return d if d.tzinfo else timezone.make_aware(d, tz.utc)


def _go(valeur):
    try:
        return Decimal(str(valeur)).quantize(Decimal("0.1"))
    except (InvalidOperation, TypeError, ValueError):
        return None


def _pourcent(valeur):
    try:
        v = float(valeur)
    except (TypeError, ValueError):
        return None
    v = v * 100 if 0 < v <= 1 else v
    return max(0, min(100, round(v)))


def _vrai(valeur):
    return str(valeur).strip().lower() in ("1", "true", "yes", "oui")


def champs_appareil(a):
    return {
        "numero_serie": str(a.get("serial_number") or "")[:50],
        "nom": str(a.get("device_name") or "")[:200],
        "modele": str(a.get("device_model_name") or a.get("model_name") or a.get("device_model") or "")[:200],
        "systeme": str(a.get("os") or "")[:20],
        "version_systeme": str(a.get("osversion") or "")[:30],
        "utilisateur": str(a.get("username") or "")[:200],
        "utilisateur_email": str(a.get("useremail") or "")[:254] if "@" in str(a.get("useremail") or "") else "",
        "numero_inventaire": str(a.get("asset_tag") or "")[:100],
        "etiquettes": ", ".join(_etiquettes(a.get("tags")))[:500],
        "supervise": _vrai(a.get("is_supervised")),
        "inscription": str(a.get("enrollment_type") or "")[:50],
        "disque_libre_go": _go(a.get("available_disk")),
        "disque_total_go": _go(a.get("total_disk")),
        "batterie": _pourcent(a.get("battery")),
        "dernier_contact": _date(a.get("date_last_beat")),
    }


@transaction.atomic
def enregistrer(client, appareils):
    """Remplace les appareils du client par ceux remontés. Renvoie (créés, mis à jour, retirés)."""
    maintenant = timezone.now()
    gardes, crees, maj = [], 0, 0
    for a in appareils:
        udid = str(a.get("deviceudid") or a.get("serial_number") or "").strip()[:100]
        if not udid or udid in gardes:
            continue
        _, cree = AppareilMosyle.objects.update_or_create(
            client=client, udid=udid, defaults={**champs_appareil(a), "vu_le": maintenant})
        crees, maj = crees + cree, maj + (not cree)
        gardes.append(udid)
    retires, _ = AppareilMosyle.objects.filter(client=client).exclude(udid__in=gardes).delete()
    return crees, maj, retires


def _noter(lien, ok, message):
    lien.derniere_synchro, lien.en_erreur, lien.dernier_resultat = timezone.now(), not ok, message[:300]
    lien.save(update_fields=["derniere_synchro", "en_erreur", "dernier_resultat"])


def _pluriel(n):
    return f"{n} appareil{'s' if n > 1 else ''}"


def _ranger(lien, appareils, journal, origine):
    crees, maj, retires = enregistrer(lien.client, appareils)
    journal.cree(crees)
    journal.maj(maj)
    n = crees + maj
    _noter(lien, True, f"{_pluriel(n)} ({origine}).")
    if retires:
        journal.note(f"{lien.client} : {_pluriel(retires)} retiré{'s' if retires > 1 else ''} (plus dans Mosyle).")


def _echec(lien, journal, message):
    _noter(lien, False, message)
    journal.erreur(f"{lien.client} : {message}")


# --- Points d'entrée (appelés par le connecteur) --------------------------------------------

def synchroniser(connecteur, journal, client=None, client_api=None):
    """Synchronise les clients reliés (ou le seul `client`). client_api : réservé aux tests."""
    liens = LienMosyle.objects.select_related("client")
    if client is not None:
        liens = liens.filter(client=client)
    liens = list(liens)
    if not liens:
        journal.note("Aucun client relié à Mosyle (bouton « Relier à Mosyle » de la fiche client).")
        return
    url = connecteur.reglage("url_api") or URL_PAR_DEFAUT
    partages = [l for l in liens if l.mode == LienMosyle.Mode.ETIQUETTE]
    if partages:
        try:
            api = client_api or ClientMosyle(connecteur.identifiants_zapram())
            tous = api.tous_les_appareils()
        except ErreurMosyle as e:
            for l in partages:
                _echec(l, journal, (_("compte Mosyle de la société : %(e)s") % {"e": e}))
        else:
            for l in partages:
                cle = l.etiquette_effective.lower()
                siens = [a for a in tous if cle and cle in (t.lower() for t in _etiquettes(a.get("tags")))]
                _ranger(l, siens, journal, (_("étiquette « %(etiquette_effective)s »") % {"etiquette_effective": l.etiquette_effective}))
    for l in liens:
        if l.mode != LienMosyle.Mode.DEDIE:
            continue
        try:
            appareils = ClientMosyle(identifiants_dedies(l, url)).tous_les_appareils()
        except ErreurMosyle as e:
            _echec(l, journal, str(e))
            continue
        _ranger(l, appareils, journal, _("compte dédié"))
    log.info("Synchronisation Mosyle : %s client(s)", len(liens))


def tester_connexion(connecteur):
    """Message de réussite, ou ErreurMosyle. Sans compte de la société, vérifie seulement la configuration."""
    ids = connecteur.identifiants_zapram()
    if not (ids.jeton_acces or ids.email or ids.mot_de_passe):
        dedies = LienMosyle.objects.filter(mode=LienMosyle.Mode.DEDIE).count()
        if dedies:
            return ((_("Pas de compte Mosyle de la société : %(dedies)s client(s) relié(s) par leur propre compte, testés à la synchronisation.") % {"dedies": dedies}))
        raise ErreurMosyle(_("Ni compte Mosyle de la société (e-mail, jeton, mot de passe) ni client relié à un compte dédié."))
    ok, message = ClientMosyle(ids).tester()
    if not ok:
        raise ErreurMosyle(message)
    return message
