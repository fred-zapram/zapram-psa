"""Réglages > Importation : envoyer un CSV, choisir les correspondances, vérifier, importer."""
from decimal import Decimal

from django.contrib import messages
from django.http import Http404, HttpResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.views.decorators.http import require_POST

from droits.views import administrateur

from . import moteur
from .champs import TYPES, cibles, par_code
from .models import Importation

APERCU_MAX = 300


def _type(valeur):
    return valeur if valeur in TYPES else "clients"


@administrateur
def accueil(request):
    type_ = _type(request.GET.get("type") or request.POST.get("type"))
    if request.method == "POST":
        fichier = request.FILES.get("fichier")
        if not fichier:
            messages.error(request, "Choisissez un fichier CSV.")
        else:
            try:
                entetes, lignes, separateur, encodage = moteur.lire_csv(fichier.read(moteur.TAILLE_MAX + 1))
            except moteur.FichierIllisible as e:
                messages.error(request, f"{fichier.name} : {e}")
            else:
                imp = Importation(type=type_, nom_fichier=fichier.name[:200], entetes=entetes, lignes=lignes,
                                  separateur=separateur, encodage=encodage, cree_par=request.user)
                imp.correspondances = {i: champ for i, (champ, _) in moteur.proposer(type_, entetes).items()}
                imp.save()
                return redirect("importation_mappage", pk=imp.pk)
    groupes = {}
    for c in cibles(type_):
        groupes.setdefault(c.groupe, []).append(c)
    return render(request, "importation/accueil.html", {
        "type": type_, "types": TYPES, "definition": TYPES[type_], "groupes": groupes,
        "onglets": [(k, d["nom"], Importation.objects.filter(type=k, etat="terminee").count())
                    for k, d in TYPES.items()],
        "historique": Importation.objects.select_related("cree_par")[:12],
        "taille_max": moteur.TAILLE_MAX // (1024 * 1024), "lignes_max": moteur.LIGNES_MAX})


@administrateur
def modele(request, type_):
    if type_ not in TYPES:
        raise Http404
    r = HttpResponse(moteur.modele_csv(type_), content_type="text/csv; charset=utf-8")
    r["Content-Disposition"] = f'attachment; filename="{TYPES[type_]["fichier"]}"'
    return r


def _en_cours(pk):
    return get_object_or_404(Importation, pk=pk)


@administrateur
def mappage(request, pk):
    imp = _en_cours(pk)
    if imp.etat == Importation.Etat.TERMINEE:
        return redirect("importation_resultat", pk=imp.pk)
    codes = par_code(imp.type)
    problemes = []
    if request.method == "POST":
        imp.correspondances = {str(i): (request.POST.get(f"col_{i}", "") if request.POST.get(f"col_{i}", "") in codes
                                        else "") for i in range(len(imp.entetes))}
        doublons = request.POST.get("doublons", "")
        imp.doublons = doublons if doublons in Importation.Doublons.values else Importation.Doublons.IGNORER
        defaut = request.POST.get("valeur_defaut", "")
        imp.valeur_defaut = defaut if defaut in dict(_defauts(imp.type)) else ""
        problemes = moteur.verifier_mappage(imp.type, imp.correspondances)
        if not problemes:
            imp.etat = Importation.Etat.APERCU
            imp.save()
            if request.POST.get("memoriser"):
                moteur.memoriser(imp)
            return redirect("importation_apercu", pk=imp.pk)
        imp.save()
    propositions = moteur.proposer(imp.type, imp.entetes)
    colonnes = []
    for i, entete in enumerate(imp.entetes):
        exemples = []
        for _, valeurs in imp.lignes:
            if valeurs[i] and valeurs[i] not in exemples:
                exemples.append(valeurs[i])
            if len(exemples) == 3:
                break
        choisi = imp.correspondances.get(str(i), "")
        colonnes.append({"i": i, "entete": entete, "exemples": exemples, "choisi": choisi,
                         "memoire": propositions[str(i)][1] == "memoire" and propositions[str(i)][0] == choisi,
                         "remplies": sum(1 for _, v in imp.lignes if v[i])})
    groupes = {}
    for c in cibles(imp.type):
        groupes.setdefault(c.groupe, []).append(c)
    return render(request, "importation/mappage.html", {
        "imp": imp, "colonnes": colonnes, "groupes": groupes, "problemes": problemes,
        "obligatoires": [c for c in cibles(imp.type) if c.obligatoire],
        "doublons": Importation.Doublons.choices, "defauts": _defauts(imp.type),
        "defaut": imp.valeur_defaut or ("client" if imp.type == "clients" else "produit"),
        "nom_type": moteur.nom_type(imp.type).lower()})


def _defauts(type_):
    from catalogue.models import Article
    from clients.models import Client
    return Client.Statut.choices if type_ == "clients" else Article.Type.choices


@administrateur
def apercu(request, pk):
    imp = _en_cours(pk)
    if imp.etat == Importation.Etat.TERMINEE:
        return redirect("importation_resultat", pk=imp.pk)
    if imp.etat == Importation.Etat.MAPPAGE:
        return redirect("importation_mappage", pk=imp.pk)
    lignes = moteur.analyser(imp)
    total = moteur.compter(lignes)
    filtre = request.GET.get("voir", "")
    visibles = [ligne for ligne in lignes if not filtre or ligne.action == filtre
                or (filtre == "avertissements" and ligne.avertissements and ligne.action != "erreur")]
    codes = par_code(imp.type)
    colonnes = [codes[c] for c in dict.fromkeys(ch for ch in imp.correspondances.values() if ch)
                if c not in ("nom", "prenom", "libelle")][:5]
    for ligne in visibles[:APERCU_MAX]:
        ligne.cellules = [_affiche(c.code, ligne.valeurs.get(c.code)) for c in colonnes]
    a_ecrire = total["creer"] + total["completer"] + total["maj"]
    return render(request, "importation/apercu.html", {
        "imp": imp, "lignes": visibles[:APERCU_MAX], "nb_visibles": len(visibles), "total": total,
        "a_ecrire": a_ecrire, "colonnes": colonnes, "filtre": filtre, "apercu_max": APERCU_MAX,
        "nom_type": moteur.nom_type(imp.type).lower()})


_LIBELLES_CHAMPS = ("categorie", "statut", "source", "type", "unite")


def _libelles():
    from catalogue.models import Article
    from clients.models import Client
    return {"categorie": dict(Client.Categorie.choices), "statut": dict(Client.Statut.choices),
            "source": dict(Client.Source.choices), "type": dict(Article.Type.choices),
            "unite": dict(Article.Unite.choices)}


def _affiche(code, valeur):
    """Valeur convertie telle qu'elle apparaîtra dans le PSA (« Collectivité », pas « collectivite »)."""
    if code in _LIBELLES_CHAMPS:
        return _libelles()[code].get(valeur, valeur or "")
    if isinstance(valeur, Decimal):
        return f"{valeur:,.2f}".replace(",", "\u202f").replace(".", ",")
    if valeur is True:
        return "oui"
    if valeur is False:
        return "non"
    return "" if valeur is None else str(valeur)


@administrateur
@require_POST
def executer(request, pk):
    imp = _en_cours(pk)
    if imp.etat != Importation.Etat.APERCU:
        return redirect("importation_resultat" if imp.etat == Importation.Etat.TERMINEE else "importation_mappage",
                        pk=imp.pk)
    compte = moteur.executer(imp, request.user)["compte"]
    messages.success(request, f"Import terminé : {compte['crees']} créé{'s' if compte['crees'] > 1 else ''}, "
                              f"{compte['mis_a_jour']} mis à jour, {compte['ignores']} ignoré"
                              f"{'s' if compte['ignores'] > 1 else ''}, {compte['erreurs']} en erreur.")
    return redirect("importation_resultat", pk=imp.pk)


@administrateur
def resultat(request, pk):
    imp = _en_cours(pk)
    if imp.etat != Importation.Etat.TERMINEE:
        return redirect("importation_apercu" if imp.etat == Importation.Etat.APERCU else "importation_mappage",
                        pk=imp.pk)
    details = imp.rapport.get("details", [])
    filtre = request.GET.get("voir", "")
    return render(request, "importation/resultat.html", {
        "imp": imp, "compte": imp.rapport.get("compte", {}), "filtre": filtre,
        "details": [d for d in details if not filtre or d["action"] == filtre
                    or (filtre == "ecrits" and d["action"] in ("creer", "completer", "maj"))],
        "rejets": sum(1 for d in details if d["action"] in ("erreur", "ignorer"))})


@administrateur
def rejets(request, pk):
    imp = get_object_or_404(Importation, pk=pk, etat=Importation.Etat.TERMINEE)
    r = HttpResponse(moteur.lignes_rejetees_csv(imp), content_type="text/csv; charset=utf-8")
    r["Content-Disposition"] = f'attachment; filename="lignes-rejetees-import-{imp.pk}.csv"'
    return r


@administrateur
@require_POST
def abandonner(request, pk):
    imp = get_object_or_404(Importation, pk=pk)
    if imp.etat != Importation.Etat.TERMINEE:
        type_ = imp.type
        imp.delete()
        messages.success(request, "Import abandonné : rien n'a été écrit.")
        return redirect(f"/reglages/importation/?type={type_}")
    return redirect("importation_resultat", pk=imp.pk)
