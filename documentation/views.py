"""Écrans de la documentation permanente : rédaction, secrets 1Password, génération, journal."""
from django.contrib import messages
from django.core.files.base import ContentFile
from django.db.models import Q
from django.http import Http404, HttpResponse, JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils.html import format_html
from django.utils.text import get_valid_filename
from django.views.decorators.http import require_POST

from clients.models import Client
from espace.views import ecran
import fichiers

from . import compilation, generation, onepassword, plan, rendu
from .forms import GenerationForm, ReglagesForm
from .models import AccesSecret, Documentation
from django.utils.translation import gettext as _


def _doc(pk):
    return Documentation.pour(get_object_or_404(Client, pk=pk))


def _elements(doc):
    """(éléments 1Password par clé, message d'erreur) ; jamais de valeur ici."""
    if not onepassword.actif():
        return {}, None
    try:
        return {e.cle: e for e in onepassword.elements(doc.coffre)}, None
    except onepassword.ErreurConnect as e:
        return {}, str(e)


def _puce(doc, elements):
    def secret(cle):
        e = elements.get(cle)
        if e is None:
            return format_html('<span class="secret-ref secret-ref--absent" title="{}">{}</span>',
                               _("Absent du coffre 1Password") if onepassword.actif() else doc.reference(cle), cle)
        return format_html('<span class="secret-ref" data-secret="{}">{} <span class="secret-valeur">••••••</span>'
                           '<button type="button" data-voir>voir</button><button type="button" data-copier>copier</button>'
                           '</span>', reverse("doc_lire_secret", args=[doc.client_id, e.id]), cle)
    return secret


def _plan(doc, active=None):
    """Les sections groupées par partie puis chapitre, pour la colonne de gauche."""
    arbre = []
    for s in doc.sections.all():
        if not arbre or arbre[-1]["partie"] != s.partie:
            arbre.append({"partie": s.partie, "chapitres": []})
        chapitres = arbre[-1]["chapitres"]
        if not chapitres or chapitres[-1]["nom"] != s.chapitre:
            chapitres.append({"nom": s.chapitre, "sections": []})
        chapitres[-1]["sections"].append(s)
    return arbre


@ecran
def liste(request):
    q = request.GET.get("q", "").strip()
    clients = Client.objects.exclude(statut=Client.Statut.SUSPECT).select_related("documentation")
    if q:
        clients = clients.filter(Q(nom__icontains=q) | Q(code__icontains=q))
    lignes = []
    for c in clients:
        doc = getattr(c, "documentation", None)
        lignes.append({"client": c, "doc": doc, "avancement": doc.avancement() if doc else None})
    lignes.sort(key=lambda l: (l["doc"] is None, l["client"].nom.lower()))
    return render(request, "documentation/liste.html", {"lignes": lignes, "q": q})


@ecran
def edition(request, pk):
    doc = _doc(pk)
    sections = list(doc.sections.all())
    section = next((s for s in sections if str(s.pk) == request.GET.get("section")), sections[0])
    if request.method == "POST":
        section = get_object_or_404(doc.sections, pk=request.POST.get("section"))
        if request.POST.get("action") == "fiche":
            section.contenu = _depuis_fiche(doc.client)
            messages.success(request, _("Section remplie depuis la fiche du client."))
        else:
            section.contenu = request.POST.get("contenu", "")
            messages.success(request, (_("« %(intitule)s » enregistrée.") % {"intitule": section.intitule}))
        section.modifie_par = request.user
        section.save()
        return redirect(f"{request.path}?section={section.pk}")
    elements, erreur = _elements(doc) if rendu.references(section.contenu) else ({}, None)
    return render(request, "documentation/edition.html", {
        "doc": doc, "client": doc.client, "section": section, "arbre": _plan(doc),
        "apercu": rendu.html(section.contenu, _puce(doc, elements)),
        "trame": plan.trame(section.cle), "avancement": doc.avancement(), "erreur_connect": erreur,
        "sites": doc.client.sites.all()})


def _depuis_fiche(c):
    """Identité du client pour la documentation. Les notes et la note privée n'y vont jamais."""
    adresse = ""
    site = c.sites.first()
    if site:
        adresse = ", ".join(x for x in [site.adresse, f"{site.code_postal} {site.commune}".strip()] if x)
    def v(x, defaut):
        return x if x else f"[[{defaut}]]"
    contacts = "\n".join(f"| {p} | {p.role} | {p.mobile or p.telephone} | {p.email} |" for p in c.contacts.all())
    return (f"## Identité\n\n| Élément | Valeur |\n|---|---|\n| Raison sociale | {c.nom} |\n"
            f"| Type de client | {c.get_categorie_display() or c.get_type_display()} |\n"
            f"| Secteur | {v(c.secteur, 'secteur')} |\n"
            f"| Adresse | {v(adresse, 'adresse')} |\n| Téléphone | {v(c.telephone, 'téléphone')} |\n"
            f"| E-mail | {v(c.email, 'e-mail')} |\n"
            + (f"| SIREN | {v(c.siren, 'SIREN')} |\n" if not c.est_particulier else "")
            + (f"| D-U-N-S | {c.duns} |\n" if c.duns else "")
            + (f"| Compte Apple (SAP) | {c.compte_apple} |\n" if c.compte_apple else "")
            + f"| Dossier Nextcloud | `{c.dossier_nextcloud}` |\n\n"
            f"## Contacts\n\n| Nom | Rôle | Téléphone | E-mail |\n|---|---|---|---|\n"
            + (contacts or "| [[nom]] | [[rôle]] | | |")
            + "\n\n## Contrat\n\n" + ("\n".join(f"- {k.get_type_display()}{' : ' + k.intitule if k.intitule else ''}"
                                               f", depuis le {k.debut:%d/%m/%Y}" for k in c.contrats.all())
                                     or "- [[type de contrat]]"))


@ecran
@require_POST
def ajouter_site(request, pk):
    doc = _doc(pk)
    nom = request.POST.get("nom", "").strip()[:80]
    if nom:
        doc.ajouter_site(nom)
        messages.success(request, (_("Chapitre « Site : %(nom)s » ajouté.") % {"nom": nom}))
    return redirect("doc_edition", pk=pk)


@ecran
def secrets(request, pk):
    doc = _doc(pk)
    elements, erreur = _elements(doc)
    cites = doc.references()
    lignes = [{"element": e, "reference": doc.reference(e.cle), "cite": e.cle in cites,
               "url": reverse("doc_lire_secret", args=[pk, e.id])}
              for e in sorted(elements.values(), key=lambda e: e.cle.lower())]
    return render(request, "documentation/secrets.html", {
        "doc": doc, "client": doc.client, "lignes": lignes, "erreur_connect": erreur,
        "connect_actif": onepassword.actif(), "manquants": [k for k in cites if k not in elements] if elements else [],
        "cites": [(k, doc.reference(k)) for k in cites], "avancement": doc.avancement()})


@ecran
@require_POST
def lire_secret(request, pk, element_id):
    """Valeur d'un secret, à la demande, journalisée. Jamais mise en cache ni enregistrée."""
    doc = _doc(pk)
    action = AccesSecret.Action.COPIE if request.POST.get("action") == "copie" else AccesSecret.Action.AFFICHAGE
    ip = request.META.get("REMOTE_ADDR")
    try:
        elements = {e.id: e for e in onepassword.elements(doc.coffre)} if onepassword.actif() else {}
        element = elements.get(element_id)
        if element is None:
            raise Http404
        valeur = onepassword.valeur(element.coffre_id, element.id)
    except onepassword.ErreurConnect as e:
        AccesSecret.objects.create(client=doc.client, cle=element_id, action=AccesSecret.Action.ECHEC,
                                   utilisateur=request.user, adresse_ip=ip)
        return JsonResponse({"erreur": str(e)}, status=502)
    AccesSecret.objects.create(client=doc.client, cle=element.cle, action=action, utilisateur=request.user,
                               adresse_ip=ip)
    reponse = JsonResponse({"valeur": valeur})
    reponse["Cache-Control"] = "no-store"
    return reponse


@ecran
def reglages(request, pk):
    doc = _doc(pk)
    form = ReglagesForm(request.POST or None, instance=doc)
    if request.method == "POST" and form.is_valid():
        form.save()
        messages.success(request, _("Réglages de la documentation enregistrés."))
        return redirect("doc_generer", pk=pk)
    retour = f"/documentation/{pk}/generer/"
    return render(request, "espace/formulaire.html", {
        "form": form, "titre": _("Réglages de la documentation"), "retour": retour,
        "fil": [(_("Documentation"), "/documentation/"), (doc.client.nom, f"/documentation/{pk}/")],
        "aide": "Le coffre 1Password porte un élément par clé citée dans la documentation (titre = clé), "
                f"plus l'élément dmg_{doc.volume} qui garde le mot de passe de l'image disque."})


@ecran
def generer(request, pk):
    doc = _doc(pk)
    form = GenerationForm(request.GET or None)
    options = form.cleaned_data if form.is_valid() else {"finale": False, "garder_vides": True}
    if not request.GET:
        options["garder_vides"] = True
    fichier = request.GET.get("fichier")
    if fichier == "tex":
        return _telecharger(generation.tex(doc, **options), _("Documentation permanente.tex"), "application/x-tex")
    if fichier == "script":
        return _telecharger(generation.script_mac(doc), f"documentation-{doc.volume}.sh", "text/x-shellscript")
    cites = doc.references()
    elements, erreur = _elements(doc)
    def caviarde(cle):
        return '<span class="caviarde">REDACTED</span>'
    apercu = []
    for s in doc.sections.all():
        if s.contenu.strip() or options["garder_vides"]:
            apercu.append((s, rendu.html(s.contenu, caviarde)))
    return render(request, "documentation/generer.html", {
        "doc": doc, "client": doc.client, "form": form, "options": options, "avancement": doc.avancement(),
        "cites": cites, "manquants": [k for k in cites if k not in elements] if elements else None,
        "erreur_connect": erreur, "connect_actif": onepassword.actif(), "apercu": apercu,
        "nextcloud": fichiers.distant(), "serveur_fichiers": fichiers.nom_serveur(), "query": request.GET.urlencode(),
        "serveur": compilation.disponible(), "noms_mot_de_passe": compilation.noms_mot_de_passe_copie(doc)})


def _telecharger(texte, nom, type_):
    r = HttpResponse(texte, content_type=f"{type_}; charset=utf-8")
    r["Content-Disposition"] = f'attachment; filename="{get_valid_filename(nom)}"'
    return r


@ecran
@require_POST
def deposer(request, pk):
    """Dépose le .tex dans <dossier client>/Documentation permanente/ sur le serveur de fichiers."""
    doc = _doc(pk)
    if not fichiers.distant():
        messages.error(request, _("Aucun serveur de fichiers n'est configuré (SERVEUR_FICHIERS)."))
        return redirect("doc_generer", pk=pk)
    finale = bool(request.POST.get("finale"))
    chemin = f"{doc.client.dossier_nextcloud.rstrip('/')}/Documentation permanente/Documentation permanente.tex"
    try:
        stockage = fichiers.stockage()
        stockage.delete(chemin)
        stockage.save(chemin, ContentFile(generation.tex(doc, finale=finale).encode()))
    except Exception as e:  # noqa: BLE001 (réseau, droits sur le serveur de fichiers)
        messages.error(request, _("Dépôt dans %(serveur)s impossible : %(e)s") % {"serveur": fichiers.nom_serveur(), "e": e})
    else:
        messages.success(request, _("Déposé dans %(serveur)s : %(chemin)s") % {"serveur": fichiers.nom_serveur(), "chemin": chemin})
    return redirect("doc_generer", pk=pk)


@ecran
@require_POST
def pdf(request, pk):
    """Compile la documentation avec ses secrets sur le serveur et la renvoie aussitôt.

    « interne » : PDF en clair, pour l'équipe, jamais enregistré. « client » : PDF chiffré
    AES-256 (mot de passe lu dans 1Password), qu'on peut aussi déposer dans Nextcloud.
    Seuls l'auteur, la date et le type de copie sont journalisés.
    """
    doc = _doc(pk)
    copie_client = request.POST.get("copie") == "client"
    options = {"finale": bool(request.POST.get("finale")), "garder_vides": bool(request.POST.get("garder_vides"))}
    possible, raison = compilation.disponible()
    if not possible:
        messages.error(request, raison)
        return redirect("doc_generer", pk=pk)
    ip = request.META.get("REMOTE_ADDR")
    def noter(action):
        AccesSecret.objects.create(client=doc.client, cle="Documentation permanente (PDF)", action=action,
                                   utilisateur=request.user, adresse_ip=ip)
    try:
        if copie_client:
            nom_mdp, mot_de_passe = compilation.mot_de_passe_copie(doc)
        octets, manquants = compilation.pdf(doc, **options)
        if copie_client:
            octets = compilation.chiffrer(octets, mot_de_passe)
            del mot_de_passe
    except onepassword.ErreurConnect as e:
        noter(AccesSecret.Action.ECHEC)
        messages.error(request, str(e))
        return redirect("doc_generer", pk=pk)
    except compilation.ErreurGeneration as e:
        noter(AccesSecret.Action.ECHEC)
        messages.error(request, format_html("{}{}", e, format_html("<pre class=\"petit\">{}</pre>", e.journal)
                                            if e.journal else ""))
        return redirect("doc_generer", pk=pk)
    noter(AccesSecret.Action.PDF_CLIENT if copie_client else AccesSecret.Action.PDF)
    if manquants:
        messages.warning(request, (_("Absents de 1Password, imprimés « REDACTED » : %(join)s.") % {"join": ', '.join(manquants)}))
    base = (_("%(valeur)s - Documentation permanente") % {"valeur": doc.client.code_client or doc.volume})
    nom = f"{base}{'' if copie_client else ' - INTERNE'}.pdf"
    if copie_client:
        messages.success(request, (_("Copie client chiffrée. Mot de passe : élément « %(nom_mdp)s » du coffre « %(coffre)s ».") % {"nom_mdp": nom_mdp, "coffre": doc.coffre}))
        if request.POST.get("deposer") and fichiers.distant():
            _deposer_pdf(request, doc, nom, octets)
    r = HttpResponse(octets, content_type="application/pdf")
    r["Content-Disposition"] = f'attachment; filename="{get_valid_filename(nom)}"'
    r["Cache-Control"] = "no-store"
    return r


def _deposer_pdf(request, doc, nom, octets):
    """La copie chiffrée seulement : un PDF en clair ne va jamais sur le serveur de fichiers."""
    chemin = f"{doc.client.dossier_nextcloud.rstrip('/')}/Documentation permanente/{nom}"
    try:
        stockage = fichiers.stockage()
        stockage.delete(chemin)
        stockage.save(chemin, ContentFile(octets))
    except Exception as e:  # noqa: BLE001 (réseau, droits sur le serveur de fichiers)
        messages.error(request, _("Dépôt dans %(serveur)s impossible : %(e)s") % {"serveur": fichiers.nom_serveur(), "e": e})
    else:
        messages.success(request, _("Copie chiffrée déposée dans %(serveur)s : %(chemin)s") % {"serveur": fichiers.nom_serveur(), "chemin": chemin})


@ecran
def journal(request):
    acces = AccesSecret.objects.select_related("client", "utilisateur")[:300]
    return render(request, "documentation/journal.html", {"acces": acces})
