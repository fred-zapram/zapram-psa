"""Synchronisation Jamf Pro : sites (rattachés aux clients), puis Mac et appareils mobiles."""
from django.utils import timezone

from integrations_datto.synchro import client_par_code

from .api import horodatage
from .models import CODE, GENRE, AppareilJamf, sites


def synchroniser(api, connecteur, journal):
    maintenant = timezone.now()
    associer = connecteur.reglage("associer_par_code")
    par_id = {}
    for s in api.sites():
        sid, nom = str(s.get("id") or ""), s.get("name") or ""
        if not sid:
            continue
        lien, cree = sites().get_or_create(integration=CODE, genre=GENRE, id_externe=sid,
                                           defaults={"libelle": nom[:255], "vu_le": maintenant})
        lien.libelle, lien.vu_le = nom[:255], maintenant
        if associer and not (lien.donnees or {}).get("manuel"):
            trouve = client_par_code(nom)
            if trouve and lien.client_id != trouve.pk:
                lien.client = trouve
                journal.note(f"Site « {nom} » rattaché à {trouve.code_client} par son code client.")
        lien.save()
        par_id[sid] = lien
    vus = set()
    for d in api.ordinateurs():
        g, h, o, u = (d.get(k) or {} for k in ("general", "hardware", "operatingSystem", "userAndLocation"))
        _enregistrer(journal, vus, f"c-{d.get('id')}", par_id.get(str((g.get("site") or {}).get("id") or "")), {
            "type": AppareilJamf.Type.ORDINATEUR, "nom": g.get("name") or "", "modele": h.get("model") or "",
            "numero_serie": h.get("serialNumber") or "",
            "systeme": " ".join(filter(None, [o.get("name"), o.get("version")])),
            "utilisateur": u.get("realname") or u.get("username") or "", "utilisateur_email": u.get("email") or "",
            "dernier_contact": horodatage(g.get("lastContactTime") or g.get("reportDate"))})
    for d in api.mobiles():
        g, h, u = (d.get(k) or {} for k in ("general", "hardware", "userAndLocation"))
        site = g.get("siteId") or (g.get("site") or {}).get("id")
        _enregistrer(journal, vus, f"m-{d.get('mobileDeviceId') or d.get('id')}", par_id.get(str(site or "")), {
            "type": AppareilJamf.Type.MOBILE, "nom": g.get("displayName") or d.get("name") or "",
            "modele": h.get("model") or "", "numero_serie": h.get("serialNumber") or "",
            "systeme": " ".join(filter(None, [d.get("deviceType") or "iOS", g.get("osVersion")])),
            "utilisateur": u.get("realName") or u.get("username") or "", "utilisateur_email": u.get("emailAddress") or "",
            "dernier_contact": horodatage(g.get("lastInventoryUpdateDate"))})
    n = AppareilJamf.objects.exclude(uid__in=vus).delete()[0]
    if n:
        journal.note(f"{n} appareil(s) disparu(s) de Jamf retiré(s).")
    return journal


def _enregistrer(journal, vus, uid, site, champs):
    if uid.endswith("-None"):
        journal.ignore()
        return
    vus.add(uid)
    champs = {k: (v[:200] if isinstance(v, str) else v) for k, v in champs.items()}
    champs["nom"] = champs["nom"] or champs["numero_serie"] or uid
    _, cree = AppareilJamf.objects.update_or_create(uid=uid, defaults={"site": site, **champs})
    journal.cree() if cree else journal.maj()
