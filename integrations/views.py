"""Réglages › Intégrations : la marketplace des connecteurs (réservée aux administrateurs)."""
import threading
from urllib.parse import quote

from django import forms
from django.conf import settings
from django.contrib import messages
from django.contrib.auth.decorators import user_passes_test
from django.db import close_old_connections
from django.http import Http404
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.views.decorators.http import require_POST

from .base import SENS
from .execution import a_lancer, en_cours, enregistrer_reglages, lancer, tester
from .models import Integration, JournalSynchro, LienExterne
from .registre import classe, classes
from .themes import ranger, theme_de
from django.utils.translation import gettext as _

administrateur = user_passes_test(lambda u: u.is_active and u.is_superuser)


def _connecteur(code):
    c = classe(code)
    if c is None:
        raise Http404("Connecteur inconnu")
    integration, _ = Integration.objects.get_or_create(code=code)
    return c(integration)


def _etat(c):
    """Pastille d'état : (genre de pastille, texte)."""
    i = c.integration
    if not i.active:
        return ("neutre", _("Désactivé"))
    if c.manquants():
        return ("attention", _("À configurer"))
    if i.statut == "erreur":
        return ("alerte", _("Erreur"))
    if i.statut == "ok":
        return ("ok", _("Connecté"))
    return ("info", _("Jamais testé"))


@administrateur
def liste(request):
    lignes = {i.code: i for i in Integration.objects.all()}
    connecteurs = []
    for cls in classes():
        c = cls(lignes.get(cls.code) or Integration.objects.create(code=cls.code))
        c.etat = _etat(c)
        connecteurs.append(c)
    vue = request.GET.get("vue", "tous")
    q = (request.GET.get("q") or "").strip()
    actifs = [c for c in connecteurs if c.integration.active]
    affiches = actifs if vue == "actifs" else connecteurs
    if q:
        mots = q.lower().split()
        affiches = [c for c in affiches if all(
            m in " ".join(str(x) for x in (c.nom, c.editeur, c.categorie, c.description, theme_de(c).titre)).lower() for m in mots)]
    groupes = [(t, liste_c, sum(1 for c in liste_c if c.integration.active)) for t, liste_c in ranger(affiches)]
    return render(request, "integrations/liste.html", {
        "groupes": groupes, "nb": len(connecteurs), "nb_actifs": len(actifs), "vue": vue, "q": q,
        "onglets": [("tous", _("Tous"), len(connecteurs)), ("actifs", _("Activés"), len(actifs))],
        "reste": f"&q={quote(q)}" if q else ""})


def _formulaire(c, data=None):
    """Formulaire des réglages ordinaires, construit à partir de Connecteur.champs."""
    champs = {}
    for ch in c.champs:
        commun = {"label": ch.libelle, "help_text": ch.aide, "required": ch.obligatoire and ch.type != "case"}
        if ch.type == "case":
            f = forms.BooleanField(**{**commun, "required": False})
        elif ch.type == "nombre":
            f = forms.IntegerField(**commun)
        elif ch.type == "url":
            f = forms.URLField(**commun, assume_scheme="https")
        elif ch.type == "email":
            f = forms.EmailField(**commun)
        elif ch.type == "choix":
            f = forms.ChoiceField(choices=[("", "—")] + list(ch.choix), **commun)
        else:
            f = forms.CharField(max_length=500, **commun)
        f.widget.attrs.setdefault("class", "case" if ch.type == "case" else "champ")
        champs[ch.code] = f
    champs["blocs"] = lambda self: [("", [[self[n]] for n in self.fields])]
    Formulaire = type("FormulaireReglages", (forms.Form,), champs)
    initial = {ch.code: c.reglage(ch.code) for ch in c.champs}
    return Formulaire(data, initial=initial)


@administrateur
def fiche(request, code):
    c = _connecteur(code)
    form = _formulaire(c, request.POST if request.method == "POST" else None)
    if request.method == "POST":
        if form.is_valid():
            enregistrer_reglages(c, form.cleaned_data, par=request.user)
            messages.success(request, _("Réglages enregistrés."))
            return redirect("integration", code=code)
        messages.error(request, _("Réglages à corriger."))
    integration = c.integration
    journal = list(integration.journal.select_related("par")[:25])
    derniers = {}
    for j in integration.journal.exclude(action__in=("test", "etat")).order_by("-debut"):
        derniers.setdefault(j.action, j)
        if len(derniers) >= len(c.synchros):
            break
    dues = set(a_lancer(c)) if integration.active else set()
    synchros = [{"s": s, "sens": SENS.get(s.sens, s.sens), "dernier": derniers.get(s.code),
                 "en_cours": en_cours(c, s.code), "due": s.code in dues} for s in c.synchros]
    secrets = [{"s": s, "variable": c.variable_secret(s), "fichier": c.fichier_coffre(s),
                "present": c.secret_present(s.code)} for s in c.secrets]
    return render(request, "integrations/fiche.html", {
        "c": c, "integration": integration, "etat": _etat(c), "form": form, "manquants": c.manquants(),
        "secrets": secrets, "synchros": synchros, "journal": journal,
        "liens": LienExterne.objects.filter(integration=code).count(),
        "liens_rattaches": LienExterne.objects.filter(integration=code, client__isnull=False).count(),
        "en_cours": any(s["en_cours"] for s in synchros),
        "bloc": c.contexte_reglages(request) if c.bloc_reglages else None})


@administrateur
@require_POST
def interrupteur(request, code):
    c = _connecteur(code)
    integration = c.integration
    activer = request.POST.get("active") == "1"
    suite = request.POST.get("suite") or ""
    retour = redirect("integrations") if suite == "liste" else redirect("integration", code=code)
    if activer == integration.active:
        return retour
    if activer and c.manquants():
        messages.error(request, _("%(nom)s ne peut pas s'activer : il manque %(champs)s.")
                       % {"nom": c.nom, "champs": ", ".join(str(m) for m in c.manquants())})
        return redirect("integration", code=code)
    integration.active = activer
    integration.modifie_par = request.user
    integration.save(update_fields=["active", "modifie_par", "modifie_le"])
    JournalSynchro.objects.create(integration=integration, action="etat", origine="manuel", par=request.user,
                                  libelle="Activé" if activer else "Désactivé", statut="ok", fin=timezone.now(),
                                  message=f"{c.nom} {'activé' if activer else 'désactivé'}.")
    if activer:
        ok, message = tester(c, par=request.user)
        if ok:
            messages.success(request, _("%(nom)s activé. %(message)s") % {"nom": c.nom, "message": message})
        else:
            messages.warning(request, _("%(nom)s activé. Le test de connexion a échoué : %(message)s")
                             % {"nom": c.nom, "message": message})
    else:
        messages.success(request, (_("%(nom)s désactivé : plus aucune synchronisation, ses écrans sont masqués.") % {"nom": c.nom}))
    return retour


@administrateur
@require_POST
def tester_vue(request, code):
    c = _connecteur(code)
    ok, message = tester(c, par=request.user)
    (messages.success if ok else messages.error)(request, message)
    return redirect("integration", code=code)


def _en_fond(code, action, user_pk):
    from django.contrib.auth import get_user_model
    try:
        c = _connecteur(code)
        lancer(c, action, par=get_user_model().objects.filter(pk=user_pk).first(), origine="manuel")
    finally:
        close_old_connections()


@administrateur
@require_POST
def synchroniser_vue(request, code, action):
    c = _connecteur(code)
    synchro = next((s for s in c.synchros if s.code == action), None)
    if synchro is None:
        raise Http404("Synchronisation inconnue")
    if not c.integration.active:
        messages.error(request, (_("Activez d'abord %(nom)s.") % {"nom": c.nom}))
    elif en_cours(c, action):
        messages.warning(request, (_("« %(libelle)s » est déjà en cours.") % {"libelle": synchro.libelle}))
    elif getattr(settings, "INTEGRATIONS_SYNCHRO_EN_FOND", True):
        # Hors de la requête : une synchro peut dépasser le délai de Gunicorn (60 s).
        threading.Thread(target=_en_fond, args=(code, action, request.user.pk), daemon=True).start()
        messages.success(request, (_("« %(libelle)s » lancée. Le journal se met à jour à la fin.") % {"libelle": synchro.libelle}))
    else:
        j = lancer(c, action, par=request.user)
        (messages.success if j.statut in ("ok", "partiel") else messages.error)(request, f"{synchro.libelle} : {j.message}")
    return redirect("integration", code=code)


@administrateur
def journal_ligne(request, code, pk):
    c = _connecteur(code)
    j = get_object_or_404(JournalSynchro.objects.select_related("par"), pk=pk, integration__code=code)
    return render(request, "integrations/journal.html", {"c": c, "j": j})
