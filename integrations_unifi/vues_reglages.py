"""Réglages › Intégrations › UniFi : clés d'API saisies à l'écran (une par organisation UniFi).

Réservé aux administrateurs. Une clé est essayée auprès d'UniFi avant d'être gardée, puis chiffrée :
elle n'est plus jamais affichée, seulement ses 4 derniers caractères.
"""
from django.contrib import messages
from django.shortcuts import get_object_or_404, redirect
from django.utils import timezone
from django.utils.translation import gettext as _
from django.views.decorators.http import require_POST

from integrations.base import ErreurConnecteur
from integrations.registre import connecteur
from integrations.views import administrateur

from .models import CleUniFi

RETOUR = "integration"


def _essayer(cle, valeur):
    """Vérifie la clé auprès d'UniFi et range le résultat dans `cle` (sans enregistrer). Renvoie (ok, message)."""
    c = connecteur("unifi")
    cle.verifiee_le = timezone.now()
    try:
        cle.consoles, cle.sites = c.verifier(valeur)
    except ErreurConnecteur as e:
        cle.statut, cle.message = "erreur", str(e)[:500]
        return False, cle.message
    cle.statut = "ok"
    cle.message = _("%(consoles)s console(s), %(sites)s site(s).") % {"consoles": cle.consoles, "sites": cle.sites}
    return True, cle.message


@administrateur
@require_POST
def ajouter(request):
    libelle = (request.POST.get("libelle") or "").strip()[:120]
    valeur = (request.POST.get("cle") or "").strip()
    if not libelle or not valeur:
        messages.error(request, _("Indiquez l'organisation et collez la clé."))
        return redirect(RETOUR, code="unifi")
    if any(c.valeur == valeur for c in CleUniFi.objects.all()):
        messages.warning(request, _("Cette clé est déjà enregistrée."))
        return redirect(RETOUR, code="unifi")
    cle = CleUniFi(libelle=libelle, ajoutee_par=request.user)
    ok, message = _essayer(cle, valeur)
    if not ok:
        messages.error(request, _("Clé non enregistrée : %(message)s") % {"message": message})
        return redirect(RETOUR, code="unifi")
    cle.valeur = valeur
    cle.save()
    messages.success(request, _("Clé « %(nom)s » ajoutée : %(message)s") % {"nom": libelle, "message": message})
    return redirect(RETOUR, code="unifi")


@administrateur
@require_POST
def verifier(request, pk):
    cle = get_object_or_404(CleUniFi, pk=pk)
    valeur = cle.valeur
    if not valeur:
        cle.statut, cle.message, cle.verifiee_le = "erreur", _("Clé illisible : la supprimer puis la saisir à nouveau."), timezone.now()
        ok, message = False, cle.message
    else:
        ok, message = _essayer(cle, valeur)
    cle.save(update_fields=["statut", "message", "consoles", "sites", "verifiee_le"])
    (messages.success if ok else messages.error)(request, f"{cle.libelle} : {message}")
    return redirect(RETOUR, code="unifi")


@administrateur
@require_POST
def supprimer(request, pk):
    cle = get_object_or_404(CleUniFi, pk=pk)
    cle.delete()
    messages.success(request, _("Clé « %(nom)s » retirée du PSA. Pensez à la révoquer aussi dans UniFi.") % {"nom": cle.libelle})
    return redirect(RETOUR, code="unifi")
