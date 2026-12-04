"""/support/postes/ : postes de prise en main et bouton « Prendre la main » des tickets.

Sous /support/ : le module Support (groupe IT) en règle l'accès. Les écrans n'existent que si
au moins un logiciel de prise en main (RustDesk, TeamViewer, AnyDesk) est activé.
"""
from functools import wraps

from django.contrib import messages
from django.core.exceptions import ValidationError
from django.db.models import Q
from django.http import Http404
from django.shortcuts import get_object_or_404, redirect, render
from django.views.decorators.http import require_POST

from espace.views import ecran, suivant
from support.models import Ticket

from . import outils, services
from .forms import PosteForm
from .models import Poste
from django.utils.translation import gettext as _


def logiciel_actif(vue):
    @wraps(vue)
    def enveloppe(request, *args, **kwargs):
        if not outils.actifs():
            raise Http404("Aucun logiciel de prise en main activé")
        return vue(request, *args, **kwargs)
    return enveloppe


@ecran
@logiciel_actif
def postes(request):
    q = (request.GET.get("q") or "").strip()
    vue = request.GET.get("vue", "tous")
    tous = Poste.objects.select_related("client", "contact", "derniere_prise_par")
    if q:
        chiffres = q.replace(" ", "")
        tous = tous.filter(Q(nom__icontains=q) | Q(identifiant__icontains=chiffres) | Q(client__nom__icontains=q)
                           | Q(client__code_client__icontains=q) | Q(contact__nom__icontains=q)
                           | Q(contact__prenom__icontains=q))
    filtres = {"tous": tous, "a_verifier": tous.filter(Q(a_verifier=True) | Q(client__isnull=True))}
    if vue not in filtres:
        vue = "tous"
    return render(request, "prise_en_main/postes.html", {
        "postes": filtres[vue][:500], "vue": vue, "q": q, "plusieurs_outils": len(outils.actifs()) > 1,
        "onglets": [("tous", _("Tous"), filtres["tous"].count()),
                    ("a_verifier", _("À vérifier"), filtres["a_verifier"].count())]})


@ecran
@logiciel_actif
def poste_formulaire(request, pk=None):
    poste = get_object_or_404(Poste, pk=pk) if pk else None
    prefixe = request.POST.get("prefixe") or None
    client = None
    if not poste and prefixe:  # ajout depuis le panneau de la fiche client
        from clients.models import Client
        client = get_object_or_404(Client, pk=request.POST.get(f"{prefixe}-client"))
    form = PosteForm(request.POST or None, instance=poste, client=client, prefix=prefixe)
    if request.method == "POST" and form.is_valid():
        p = form.save()
        messages.success(request, (_("Poste %(p)s enregistré.") % {"p": p}))
        return redirect(suivant(request, "postes_distance"))
    if request.method == "POST" and prefixe:
        erreurs = " ".join(e for liste in form.errors.values() for e in liste)
        messages.error(request, (_("Poste non enregistré : %(erreurs)s") % {"erreurs": erreurs}))
        return redirect(suivant(request, "postes_distance"))
    return render(request, "prise_en_main/poste_formulaire.html", {"form": form, "poste": poste})


@ecran
@logiciel_actif
@require_POST
def poste_supprimer(request, pk):
    poste = get_object_or_404(Poste, pk=pk)
    poste.delete()
    messages.success(request, (_("Poste %(poste)s retiré de la liste.") % {"poste": poste}))
    return redirect(suivant(request, "postes_distance"))


@ecran
@logiciel_actif
@require_POST
def prendre_la_main(request, numero):
    t = get_object_or_404(Ticket.objects.select_related("client", "demandeur"), numero=numero)
    poste = None
    if request.POST.get("poste"):
        poste = get_object_or_404(Poste, pk=request.POST["poste"])
        code = poste.outil
    else:
        code = request.POST.get("outil") or outils.actifs()[0].code
    connecteur = outils.actif(code)
    if connecteur is None:
        messages.error(request, _("Ce logiciel de prise en main n'est pas activé."))
        return redirect("ticket", numero=numero)
    try:
        poste, lien = services.prendre_la_main(
            t, request.user, connecteur, poste=poste,
            identifiant=request.POST.get("identifiant", ""), nom=request.POST.get("nom", ""),
            enregistrer=bool(request.POST.get("enregistrer")), lancer_chrono=bool(request.POST.get("chrono")))
    except ValidationError as e:
        messages.error(request, " ".join(e.messages))
        return redirect("ticket", numero=numero)
    services.memoriser_ouverture(request, t, lien, poste.libelle if poste else "", connecteur.nom)
    return redirect("ticket", numero=numero)
