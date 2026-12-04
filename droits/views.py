from django.conf import settings
from django.contrib import messages
from django.contrib.auth import get_user_model
from django.contrib.auth.decorators import user_passes_test
import json

from django.http import JsonResponse
from django.shortcuts import redirect, render
from django.views.decorators.http import require_POST

from support import authentik

from .models import GroupeAuthentik, Module, PreferenceMenu, Synchronisation
from .modules import PAR_CODE, REPLIABLES, disponibles, menu_replis, modules_de, ordre_menu
from .synchro import ErreurAuthentik, synchroniser
from django.utils.translation import gettext as _

administrateur = user_passes_test(lambda u: u.is_active and u.is_superuser)


# Groupes d'accès aux applications d'Authentik (« Nextcloud - utilisateurs », « 1Password - utilisateurs »,
# « Apple Business Manager - utilisateurs », « Support - clients »…) : ils ouvrent une application, pas un module.
SUFFIXES_ACCES = (" - utilisateurs", " - administrateurs", " - clients")


def _technique(nom):
    """Groupe qui ne sert pas à choisir un module : accès à une application, admin d'Authentik, liste d'exclusion."""
    return (nom.lower().endswith(SUFFIXES_ACCES) or nom == "authentik Admins"
            or nom in settings.DROITS_GROUPES_IGNORES)


@administrateur
def droits(request):
    groupes = [g for g in GroupeAuthentik.objects.prefetch_related("membres", "modules") if not _technique(g.nom)]
    presents = {d.code for d in disponibles()}
    modules = [m for m in Module.objects.prefetch_related("groupes") if m.definition and m.code in presents]
    if request.method == "POST":
        valides = {str(g.pk) for g in groupes}
        for m in modules:
            m.tous = request.POST.get(f"tous_{m.code}") == "1"
            m.save(update_fields=["tous"])
            choisis = [pk for pk in request.POST.getlist(f"groupes_{m.code}") if pk in valides]
            ajout = request.POST.get(f"ajout_{m.code}", "")
            if ajout in valides:
                choisis.append(ajout)
            m.groupes.set(choisis)
        messages.success(request, _("Droits d'accès enregistrés. Ils s'appliquent dès la prochaine page ouverte."))
        return redirect("droits")

    # Seuls les groupes rattachés à un module s'affichent ; les autres restent proposés dans une liste.
    utilises = [g for g in groupes if g.modules.all()]
    autres = [g for g in groupes if not g.modules.all() and g.present is not False]
    for m in modules:
        m.choisis = {g.pk for g in m.groupes.all()}
    User = get_user_model()
    comptes = []
    for u in User.objects.filter(is_active=True, is_staff=True).prefetch_related("groupes_authentik"):
        ouverts = modules_de(u)
        comptes.append({"user": u, "groupes": [g for g in u.groupes_authentik.all() if not _technique(g.nom)],
                        "modules": [PAR_CODE[m.code].nom for m in modules if m.code in ouverts]})
    return render(request, "droits/droits.html", {
        "liste_modules": modules, "groupes": utilises, "autres": autres, "comptes": comptes,
        "ignores": GroupeAuthentik.objects.count() - len(utilises),
        "derniere": Synchronisation.objects.first(), "api": authentik.configure(),
        "groupe_utilisateurs": settings.PSA_GROUPE_UTILISATEURS,
        "manquants": [g for g in utilises if g.present is not True]})


@administrateur
@require_POST
def synchroniser_vue(request):
    try:
        messages.success(request, synchroniser(par=request.user))
    except ErreurAuthentik as e:
        messages.error(request, str(e))
    return redirect("droits")


@require_POST
def menu_ordre(request):
    """Enregistre l'ordre des modules choisi par glisser-déposer dans la barre latérale."""
    if not (request.user.is_authenticated and request.user.is_staff):
        return JsonResponse({"erreur": _("connexion requise")}, status=403)
    try:
        codes = json.loads(request.POST.get("ordre", "[]"))
    except ValueError:
        codes = None
    if not isinstance(codes, list):
        return JsonResponse({"erreur": _("ordre illisible")}, status=400)
    propres = []
    for c in codes:
        if isinstance(c, str) and c in PAR_CODE and c not in propres:
            propres.append(c)
    PreferenceMenu.objects.update_or_create(user=request.user, defaults={"ordre": propres})
    return JsonResponse({"ordre": ordre_menu(request.user)})


@require_POST
def menu_replis_enregistrer(request):
    """Enregistre les groupes de la barre latérale que la personne a repliés."""
    if not (request.user.is_authenticated and request.user.is_staff):
        return JsonResponse({"erreur": _("connexion requise")}, status=403)
    try:
        codes = json.loads(request.POST.get("replis", "[]"))
    except ValueError:
        codes = None
    if not isinstance(codes, list):
        return JsonResponse({"erreur": _("liste illisible")}, status=400)
    propres = sorted({c for c in codes if isinstance(c, str) and c in REPLIABLES})
    PreferenceMenu.objects.update_or_create(user=request.user, defaults={"replis": propres})
    return JsonResponse({"replis": sorted(menu_replis(request.user))})
