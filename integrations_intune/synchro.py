"""Synchronisation des appareils Intune, locataire par locataire."""
from django.utils import timezone

from .api import ClientGraph, horodatage
from .models import AppareilIntune, locataires


def synchroniser(connecteur, journal, liens=None):
    maintenant = timezone.now()
    for lien in (liens if liens is not None else locataires().filter(client__isnull=False)):
        try:
            vus = set()
            for d in ClientGraph(connecteur, lien.id_externe).appareils():
                uid = d.get("id")
                if not uid:
                    journal.ignore()
                    continue
                vus.add(uid)
                _, cree = AppareilIntune.objects.update_or_create(uid=uid, defaults={
                    "locataire": lien,
                    "nom": (d.get("deviceName") or uid)[:200],
                    "systeme": (d.get("operatingSystem") or "")[:50],
                    "version_systeme": (d.get("osVersion") or "")[:50],
                    "fabricant": (d.get("manufacturer") or "")[:100],
                    "modele": (d.get("model") or "")[:200],
                    "numero_serie": (d.get("serialNumber") or "")[:100],
                    "utilisateur": (d.get("userDisplayName") or "")[:200],
                    "utilisateur_email": (d.get("userPrincipalName") or d.get("emailAddress") or "")[:254],
                    "conformite": (d.get("complianceState") or "")[:30],
                    "chiffre": bool(d.get("isEncrypted")),
                    "dernier_contact": horodatage(d.get("lastSyncDateTime")),
                })
                journal.cree() if cree else journal.maj()
            AppareilIntune.objects.filter(locataire=lien).exclude(uid__in=vus).delete()
            lien.vu_le = maintenant
            lien.donnees = {**(lien.donnees or {}), "erreur": "", "appareils": len(vus)}
            lien.save(update_fields=["vu_le", "donnees", "modifie_le"])
        except Exception as e:  # noqa: BLE001 : un locataire en échec n'arrête pas les autres
            lien.donnees = {**(lien.donnees or {}), "erreur": str(e)[:300]}
            lien.save(update_fields=["donnees", "modifie_le"])
            journal.erreur(f"Locataire de {lien.client or lien.libelle} : {e}")
    return journal
