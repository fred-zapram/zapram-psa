"""Réglages › Installation : l'assistant de premier lancement, et son récapitulatif.

Chaque étape s'enregistre (« fait ») ou se passe (« passé ») ; on y revient quand on veut depuis le
récapitulatif. L'adresse /reglages/ est déjà réservée aux administrateurs (droits.middleware) ; les
vues le vérifient aussi.
"""
from django.contrib import messages
from django.contrib.auth.decorators import user_passes_test
from django.http import Http404, HttpResponse, HttpResponseNotModified
from django.shortcuts import redirect, render
from django.templatetags.static import static
from django.utils import timezone
from django.views.decorators.http import require_POST

from config.theme import societe_nom, theme_actif

from langues import donnees_depart

from .catalogue import ETAPES, ETAPES_PAR_CODE, etape_suivante
from .forms import CharteForm, OptionsForm, SocieteForm, TechnosForm
from .models import Installation, Logo
from .options import options_environnement
from django.utils.translation import gettext as _

administrateur = user_passes_test(lambda u: u.is_active and u.is_superuser)


def a_reprendre():
    """L'assistant attend-il encore l'administrateur ? (jamais ouvert, ou ouvert sans être terminé)"""
    i = Installation.courante()
    return i is None or i.termine_le is None


def _apres(request, etape):
    """Où aller après une étape : le récapitulatif si on y venait, sinon l'étape suivante."""
    if request.POST.get("retour") == "recap":
        return redirect("installation")
    suivante = etape_suivante(etape.code)
    return redirect("installation_etape", suivante.code) if suivante else redirect("installation_fin")


def _marquer(installation, etape, etat, user):
    installation.etapes = {**(installation.etapes or {}), etape: etat}
    installation.modifie_par = user
    installation.save()


@administrateur
def recapitulatif(request):
    i = Installation.obtenir()
    lignes = [{"e": e, "etat": (i.etapes or {}).get(e.code, "")} for e in ETAPES]
    return render(request, "installation/recapitulatif.html", {
        "installation": i, "lignes": lignes, "societe_nom": societe_nom(i),
        "passees": [ligne for ligne in lignes if ligne["etat"] != "fait"]})


@administrateur
def etape(request, code):
    e = ETAPES_PAR_CODE.get(code)
    if e is None:
        raise Http404("Étape inconnue")
    i = Installation.obtenir()
    if request.method == "POST" and "passer" in request.POST:
        if (i.etapes or {}).get(code) != "fait":
            _marquer(i, code, "passe", request.user)
        return _apres(request, e)

    donnees = (request.POST, request.FILES) if request.method == "POST" else ()
    form = _formulaire(e, i, donnees)
    if request.method == "POST" and form.is_valid():
        _enregistrer(e, i, form)
        _marquer(i, code, "fait", request.user)
        messages.success(request, (_("%(titre)s : enregistré.") % {"titre": e.titre}))
        return _apres(request, e)

    index = [x.code for x in ETAPES].index(code)
    return render(request, "installation/etape.html", {
        "etape": e, "form": form, "installation": i, "index": index + 1, "total": len(ETAPES),
        "etapes": [{"e": x, "etat": (i.etapes or {}).get(x.code, ""), "courante": x.code == code} for x in ETAPES],
        "precedente": ETAPES[index - 1] if index else None,
        "retour": request.GET.get("retour") or request.POST.get("retour") or "",
        "options_env": sorted(options_environnement())})


def _formulaire(e, i, donnees):
    if e.code == "societe":
        form = SocieteForm(*donnees, instance=i)
        if not i.societe_nom:
            form.initial["societe_nom"] = societe_nom(i) if societe_nom(i) != "Mon entreprise" else ""
        return form
    if e.code == "charte":
        logos = {x.cle: x for x in Logo.objects.defer("contenu")}
        t = theme_actif()
        apercus = {cle: static(relatif) for cle, relatif in t["fichiers"].items()}
        return CharteForm(*donnees, installation=i, couleurs_theme=t["couleurs"], logos=logos, apercus=apercus)
    if e.code == "options":
        return OptionsForm(*donnees, installation=i, imposees=options_environnement())
    return TechnosForm(*donnees, questions=e.questions, installation=i)


def _enregistrer(e, i, form):
    if e.code == "societe":
        avant = Installation.objects.filter(pk=i.pk).values_list("langue", flat=True).first() or ""
        form.save()
        if i.langue and i.langue != avant:
            donnees_depart.adapter(i.langue)
    elif e.code == "charte":
        form.enregistrer()
    elif e.code == "options":
        i.options = form.codes()
    else:
        i.technos = {**(i.technos or {}), **{q.code: form.cleaned_data[q.code] for q in e.questions}}
    i.save()


@administrateur
def fin(request):
    i = Installation.obtenir()
    if request.method == "POST":
        i.termine_le = i.termine_le or timezone.now()
        i.modifie_par = request.user
        i.save()
        messages.success(request, _("Installation terminée. Vous pouvez revenir sur chaque étape depuis "
                                  "Réglages › Installation."))
        return redirect("accueil")
    lignes = [{"e": e, "etat": (i.etapes or {}).get(e.code, "")} for e in ETAPES]
    return render(request, "installation/fin.html", {
        "installation": i, "lignes": lignes, "passees": [ligne for ligne in lignes if ligne["etat"] != "fait"]})


@administrateur
@require_POST
def plus_tard(request):
    """« Terminer plus tard » : ne plus ouvrir l'assistant au lancement, les étapes restent à faire."""
    i = Installation.obtenir()
    i.termine_le = i.termine_le or timezone.now()
    i.modifie_par = request.user
    i.save()
    messages.info(request, _("Assistant mis de côté : reprenez-le quand vous voulez depuis Réglages › Installation."))
    return redirect("accueil")


def logo(request, cle):
    """Logo importé dans l'assistant. Public : il s'affiche sur la page de connexion et le portail."""
    fichier = Logo.objects.filter(cle=cle).first()
    if fichier is None:
        raise Http404("Pas de logo")
    etag = f'"{fichier.empreinte}"'
    if request.headers.get("If-None-Match") == etag:
        return HttpResponseNotModified()
    reponse = HttpResponse(bytes(fichier.contenu), content_type=fichier.type_mime)
    reponse["ETag"] = etag
    reponse["Cache-Control"] = "public, max-age=31536000, immutable" if request.GET.get("v") == fichier.empreinte \
        else "public, max-age=300"
    reponse["X-Content-Type-Options"] = "nosniff"
    # Un SVG ouvert seul ne doit rien exécuter, même s'il avait échappé au contrôle à l'import.
    reponse["Content-Security-Policy"] = "default-src 'none'; style-src 'unsafe-inline'; img-src data:; sandbox"
    return reponse
