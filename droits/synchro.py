"""Groupes Authentik dans Zapram PSA : à la connexion (claims) et par l'API (bouton « Synchroniser »).

L'API est lue avec le jeton du compte de service déjà utilisé pour les invitations au portail
(SUPPORT_AUTHENTIK_JETON, secret du serveur). Lecture seule : rien n'est écrit dans Authentik.
"""
from django.contrib.auth import get_user_model
from django.db import transaction
from django.utils import timezone

from support import authentik
from support.authentik import ErreurAuthentik

from .models import GroupeAuthentik, Synchronisation


def enregistrer_groupes(user, noms):
    """À chaque connexion : les groupes du compte, tels qu'Authentik les annonce."""
    groupes = [GroupeAuthentik.objects.get_or_create(nom=nom)[0] for nom in sorted(set(noms))]
    GroupeAuthentik.objects.filter(pk__in=[g.pk for g in groupes]).update(present=True, vu_le=timezone.now())
    user.groupes_authentik.set(groupes)


def _tous_les_groupes():
    groupes, page = [], 1
    while page:
        reponse = authentik._appel("GET", "/core/groups/", page=page, page_size=100, include_users="true")
        groupes += reponse.get("results", [])
        page = (reponse.get("pagination") or {}).get("next") or 0
        if page and page > 50:  # garde-fou
            break
    return groupes


def synchroniser(par=None):
    """Relit tous les groupes d'Authentik et leurs membres. Renvoie le résumé affiché à l'écran."""
    if not authentik.configure():
        raise ErreurAuthentik("La synchronisation n'est pas réglée : il manque le jeton Authentik du PSA "
                              "(SUPPORT_AUTHENTIK_JETON).")
    try:
        distants = _tous_les_groupes()
    except ErreurAuthentik as e:
        Synchronisation.objects.create(par=par, reussie=False, resume=str(e))
        raise
    maintenant = timezone.now()
    User = get_user_model()
    comptes = {u.username: u for u in User.objects.filter(username__startswith="ak-")}
    par_mail = {u.email.lower(): u for u in comptes.values() if u.email}
    membres_de = {u.pk: set() for u in comptes.values()}

    with transaction.atomic():
        vus = set()
        nouveaux = 0
        for d in distants:
            nom = d.get("name") or ""
            if not nom:
                continue
            g, cree = GroupeAuthentik.objects.get_or_create(nom=nom)
            nouveaux += cree
            g.uuid, g.present, g.vu_le = str(d.get("pk") or ""), True, maintenant
            g.save(update_fields=["uuid", "present", "vu_le"])
            vus.add(g.pk)
            for m in d.get("users_obj") or []:
                u = comptes.get(f"ak-{m.get('uid')}") or par_mail.get((m.get("email") or "").lower())
                if u:
                    membres_de[u.pk].add(g.pk)
        absents = GroupeAuthentik.objects.exclude(pk__in=vus)
        nb_absents = absents.count()
        absents.update(present=False)
        for u in comptes.values():
            u.groupes_authentik.set(membres_de[u.pk])

    resume = (f"{len(vus)} groupe{'s' if len(vus) > 1 else ''} lu{'s' if len(vus) > 1 else ''} dans Authentik"
              f"{f', dont {nouveaux} nouveau' + ('x' if nouveaux > 1 else '') if nouveaux else ''}"
              f"{f' ; {nb_absents} introuvable' + ('s' if nb_absents > 1 else '') if nb_absents else ''}"
              f" ; {len(comptes)} compte{'s' if len(comptes) > 1 else ''} du PSA mis à jour.")
    Synchronisation.objects.create(par=par, reussie=True, resume=resume)
    return resume
