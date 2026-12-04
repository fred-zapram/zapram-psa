"""Écrans du parc d'un client (/clients/<pk>/parc/, Relation client) et du périmètre d'un contrat
(/contrats/<pk>/perimetre/, Commerce, donc réservé au groupe Sales par droits.middleware)."""
from django.contrib import messages
from django.db import transaction
from django.shortcuts import get_object_or_404, redirect, render
from django.views.decorators.http import require_POST

from clients.models import Client, Contact, Contrat
from espace.views import ecran, suivant

from . import services
from .forms import AppareilForm, ServiceForm
from .models import Appareil, Perimetre, ServiceCouvert, UtilisateurCouvert, perimetre_de
from django.utils.translation import gettext as _, ngettext


# --- Parc d'un client -------------------------------------------------------------------

@ecran
def parc_client(request, pk):
    client = get_object_or_404(Client, pk=pk)
    vue = request.GET.get("vue", "actifs")
    tous = list(Appareil.objects.filter(client=client).select_related("contact", "contrat")
                .prefetch_related("sources"))
    actifs = [a for a in tous if a.actif]
    retires = [a for a in tous if not a.actif]
    a_relier = [a for a in actifs if not a.contact_id and (a.utilisateur_email or a.utilisateur)]
    liste = {"actifs": actifs, "retires": retires, "a_relier": a_relier}.get(vue, actifs)
    contrats_msp = [c for c in Contrat.objects.filter(client=client, perimetre__isnull=False) if c.en_cours()]
    onglets = [("actifs", _("En service"), len(actifs)), ("a_relier", _("Utilisateur à relier"), len(a_relier)),
               ("retires", _("Retirés"), len(retires))]
    return render(request, "parc/parc_client.html", {
        "client": client, "appareils": liste, "vue": vue, "onglets": onglets,
        "par_type": _par_type(actifs), "contrats_msp": contrats_msp,
        "non_couverts": len(services.non_couverts(client)) if contrats_msp else 0,
    })


def _par_type(appareils):
    libelles = dict(Appareil.Type.choices)
    compte = {}
    for a in appareils:
        compte[a.type] = compte.get(a.type, 0) + 1
    return [(libelles[t], compte[t]) for t in libelles if t in compte]


@ecran
@require_POST
def parc_actualiser(request, pk):
    client = get_object_or_404(Client, pk=pk)
    bilan = services.consolider([client])
    messages.success(request, (_("Parc relu : %(valeur)s nouveau(x), %(valeur2)s retiré(s).") % {"valeur": bilan['ajoutes'], "valeur2": bilan['retires']}))
    return redirect(suivant(request, f"/clients/{client.pk}/parc/"))


@ecran
def appareil_formulaire(request, pk, appareil_pk=None):
    client = get_object_or_404(Client, pk=pk)
    appareil = get_object_or_404(Appareil, pk=appareil_pk, client=client) if appareil_pk else None
    form = AppareilForm(request.POST or None, instance=appareil, client=client)
    retour = suivant(request, f"/clients/{client.pk}/parc/")
    if request.method == "POST":
        if "supprimer" in request.POST and appareil and appareil.saisi_a_la_main:
            appareil.delete()
            messages.success(request, _("Appareil supprimé."))
            return redirect(retour)
        if form.is_valid():
            a = form.save()
            services.rattacher_aux_contrats(client)
            messages.success(request, (_("%(a)s enregistré.") % {"a": a}))
            return redirect(retour)
    return render(request, "espace/formulaire.html", {
        "form": form, "titre": str(appareil) if appareil else _("Ajouter un appareil"),
        "sous_titre": (", ".join(appareil.libelles_sources) and _("Remonté par ") + ", ".join(appareil.libelles_sources))
        if appareil else _("Un appareil qu'aucun outil ne remonte : imprimante, NAS, borne Wi-Fi…"),
        "retour": retour, "supprimable": bool(appareil and appareil.saisi_a_la_main),
        "fil": [(_("Clients"), "/clients/"), (client.nom, f"/clients/{client.pk}/"), (_("Parc"), f"/clients/{client.pk}/parc/")],
    })


@ecran
@require_POST
def appareil_creer_contact(request, pk, appareil_pk):
    """Crée le contact de l'utilisateur d'un appareil (nom et e-mail venus de l'outil) et l'y relie."""
    client = get_object_or_404(Client, pk=pk)
    a = get_object_or_404(Appareil, pk=appareil_pk, client=client)
    email = a.utilisateur_email.strip()
    contact = client.contacts.filter(email__iexact=email).first() if email else None
    if contact is None:
        morceaux = (a.utilisateur or email.split("@")[0]).strip().split(" ", 1)
        prenom, nom = (morceaux[0], morceaux[1]) if len(morceaux) == 2 else ("", morceaux[0])
        contact = Contact.objects.create(prenom=prenom[:100], nom=(nom or email)[:100], email=email)
        contact.clients.add(client)
        messages.success(request, (_("Contact %(contact)s créé.") % {"contact": contact}))
    a.contact, a.contact_choisi = contact, False
    a.save(update_fields=["contact", "contact_choisi", "modifie_le"])
    services.rattacher_aux_contrats(client)
    return redirect(suivant(request, f"/clients/{client.pk}/parc/"))


# --- Périmètre d'un contrat ---------------------------------------------------------------

@ecran
def perimetre(request, pk):
    contrat = get_object_or_404(Contrat.objects.select_related("client"), pk=pk)
    p = perimetre_de(contrat)
    if request.method == "POST":
        return _action(request, contrat, p)
    client = contrat.client
    contexte = {"contrat": contrat, "client": client, "perimetre": p, "en_cours": contrat.en_cours()}
    if p:
        couverts = list(contrat.appareils_couverts.select_related("contact").prefetch_related("sources")
                        .order_by("retire_le", "type", "nom"))
        utilisateurs = list(contrat.utilisateurs_couverts.select_related("contact"))
        pris = {u.contact_id for u in utilisateurs}
        contexte.update({
            "compteurs": services.compteurs(contrat),
            "couverts": [a for a in couverts if a.actif],
            "couverts_retires": [a for a in couverts if not a.actif],
            "non_couverts": [a for a in services.non_couverts(client) if a.contrat_id != contrat.pk],
            "hors_contrat": list(Appareil.objects.filter(client=client, exclu=True, retire_le__isnull=True)),
            "utilisateurs": [u for u in utilisateurs if not u.exclu],
            "utilisateurs_exclus": [u for u in utilisateurs if u.exclu],
            "contacts_libres": [c for c in client.contacts.order_by("nom", "prenom") if c.pk not in pris],
            "services": list(contrat.services_couverts.all()),
            "service_form": ServiceForm(),
            "services_connus": sorted(set(ServiceCouvert.objects.values_list("libelle", flat=True))),
            "autre_auto": services.contrat_msp_automatique(client) not in (None, contrat),
        })
    return render(request, "parc/perimetre.html", contexte)


def _ids(request):
    return [int(i) for i in request.POST.getlist("appareil") if str(i).isdigit()]


@transaction.atomic
def _action(request, contrat, p):
    action = request.POST.get("action", "")
    client = contrat.client
    retour = redirect(f"/contrats/{contrat.pk}/perimetre/")
    if action == "activer":
        if not p:
            Perimetre.objects.create(contrat=contrat)
            services.rattacher_aux_contrats(client)
            messages.success(request, _("Contrat MSP : les appareils du client sont rattachés."))
        return retour
    if not p:
        return retour
    if action == "desactiver":
        contrat.appareils_couverts.update(contrat=None)
        contrat.utilisateurs_couverts.all().delete()
        contrat.services_couverts.all().delete()
        p.delete()
        messages.success(request, _("Ce contrat ne couvre plus d'appareils, d'utilisateurs ni de services."))
        return redirect(f"/contrats/{contrat.pk}/perimetre/")
    if action == "reglages":
        p.auto_appareils = request.POST.get("auto_appareils") == "1"
        p.auto_utilisateurs = request.POST.get("auto_utilisateurs") == "1"
        p.save()
        services.rattacher_aux_contrats(client)
        messages.success(request, _("Réglages du périmètre enregistrés."))
    elif action == "rattacher":
        n = Appareil.objects.filter(client=client, pk__in=_ids(request)).update(contrat=contrat, exclu=False)
        if p.auto_utilisateurs:
            services.compter_utilisateurs(contrat)
        messages.success(request, (ngettext("%(n)s appareil rattaché au contrat.", "%(n)s appareils rattachés au contrat.", n) % {"n": n}))
    elif action == "retirer":
        # Retiré à la main : marqué « hors contrat » pour ne pas revenir à la prochaine synchronisation.
        n = Appareil.objects.filter(contrat=contrat, pk__in=_ids(request)).update(contrat=None, exclu=True)
        if p.auto_utilisateurs:
            services.compter_utilisateurs(contrat)
        messages.success(request, (ngettext("%(n)s appareil sorti du contrat.", "%(n)s appareils sortis du contrat.", n) % {"n": n}))
    elif action == "ajouter_utilisateur":
        contact = get_object_or_404(Contact, pk=request.POST.get("contact"), clients=client)
        u, cree = UtilisateurCouvert.objects.get_or_create(contrat=contrat, contact=contact)
        if not cree:
            u.exclu, u.origine = False, UtilisateurCouvert.Origine.MANUEL
            u.save()
        messages.success(request, (_("%(contact)s est couvert par le contrat.") % {"contact": contact}))
    elif action == "retirer_utilisateur":
        u = get_object_or_404(UtilisateurCouvert, pk=request.POST.get("utilisateur"), contrat=contrat)
        if u.origine == UtilisateurCouvert.Origine.AUTO:
            u.exclu = True  # sinon il reviendrait avec son appareil
            u.save()
        else:
            u.delete()
        messages.success(request, (_("%(contact)s n'est plus compté.") % {"contact": u.contact}))
    elif action == "ajouter_service":
        form = ServiceForm(request.POST)
        if form.is_valid():
            s = form.save(commit=False)
            s.contrat = contrat
            s.save()
            messages.success(request, (_("Service « %(libelle)s » ajouté.") % {"libelle": s.libelle}))
        else:
            messages.error(request, _("Service non ajouté : indiquez son nom et une quantité."))
    elif action == "quantite_service":
        s = get_object_or_404(ServiceCouvert, pk=request.POST.get("service"), contrat=contrat)
        q = request.POST.get("quantite", "")
        if q.isdigit() and int(q) > 0:
            s.quantite = int(q)
            s.save(update_fields=["quantite"])
    elif action == "supprimer_service":
        ServiceCouvert.objects.filter(pk=request.POST.get("service"), contrat=contrat).delete()
        messages.success(request, _("Service retiré."))
    return retour
