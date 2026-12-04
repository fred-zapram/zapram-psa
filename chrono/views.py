"""Boutons du chrono : chaque action revient à la page d'origine (champ « suivant »)."""
from django.contrib import messages
from django.core.exceptions import PermissionDenied
from django.http import Http404, JsonResponse
from django.shortcuts import get_object_or_404, redirect
from django.views.decorators.http import require_POST

from droits.modules import module_de
from espace.views import ecran, suivant

from . import cibles, services
from .models import Chrono
from django.utils.translation import gettext as _


def _reponse(request, chrono=None, defaut="/"):
    if request.headers.get("X-Requested-With") == "fetch":
        if chrono is None or not chrono.pk:
            return JsonResponse({"etat": "aucun"})
        return JsonResponse({"etat": "marche" if chrono.en_marche else "pause", "secondes": chrono.secondes(),
                             "id": chrono.pk})
    return redirect(suivant(request, defaut))


def _le_mien(request, pk):
    return get_object_or_404(Chrono.objects.select_related("content_type"), pk=pk, utilisateur=request.user)


def _url_cible(chrono):
    cible, objet = cibles.pour_type(chrono.content_type), chrono.cible
    return cible.url(objet) if cible and objet else "/"


@ecran
@require_POST
def demarrer(request):
    objet = cibles.depuis_cle(request.POST.get("cible"))
    if objet is None:
        raise Http404("Fiche introuvable.")
    code = module_de(cibles.pour(objet).url(objet))
    if code and code not in request.modules:
        raise PermissionDenied(_("Module fermé à ce compte."))
    chrono = services.demarrer(request.user, objet)
    return _reponse(request, chrono, cibles.pour(objet).url(objet))


@ecran
@require_POST
def pause(request, pk):
    chrono = services.pause(_le_mien(request, pk))
    return _reponse(request, chrono, _url_cible(chrono))


@ecran
@require_POST
def reprendre(request, pk):
    chrono = services.reprendre(_le_mien(request, pk))
    return _reponse(request, chrono, _url_cible(chrono))


@ecran
@require_POST
def arreter(request, pk):
    chrono = _le_mien(request, pk)
    retour = _url_cible(chrono)
    cible = cibles.pour_type(chrono.content_type)
    donnees = {}
    if cible and cible.formulaire:
        form = cible.formulaire(request.POST)
        if not form.is_valid():
            messages.error(request, _("Arrêt refusé : ") + "; ".join(
                f"{k} : {' '.join(v)}" for k, v in form.errors.items()))
            return redirect(suivant(request, retour))
        donnees = form.cleaned_data
    minutes = request.POST.get("minutes", "")
    minutes = int(minutes) if minutes.isdigit() and 0 < int(minutes) <= 24 * 60 else None
    try:
        saisie = services.arreter(chrono, donnees, minutes=minutes)
    except services.ChronoRefuse as e:
        messages.error(request, str(e))
        return redirect(suivant(request, "/"))
    messages.success(request, (_("Chrono arrêté : %(duree)s enregistrées.") % {"duree": getattr(saisie, 'duree_texte', '')})
                     if getattr(saisie, "duree_texte", "") else _("Chrono arrêté, temps enregistré."))
    return redirect(suivant(request, retour))


@ecran
@require_POST
def abandonner(request, pk):
    chrono = _le_mien(request, pk)
    retour = _url_cible(chrono)
    services.abandonner(chrono)
    messages.success(request, _("Chrono abandonné, rien n'a été compté."))
    return _reponse(request, None, retour)
