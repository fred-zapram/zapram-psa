"""Portail support, côté public (sans connexion).

Deux portes pour ceux qui n'ont pas (ou plus) leur mot de passe :

1. **Signaler un incident sans se connecter.** La personne est reconnue à son adresse
   mail : un contact du PSA qui porte cette adresse, sinon le domaine mail d'un client
   (clients.DomaineMail). Sinon le ticket arrive « à qualifier », comme un mail d'un
   inconnu. Rien du ticket n'est affiché ici : l'accusé de réception et les réponses
   partent à l'adresse saisie, donc seul son vrai titulaire les lit.

2. **Créer son compte en autonomie.** Ouvert aux contacts connus et aux adresses d'un
   domaine de client où l'inscription est libre. Un lien signé, envoyé à l'adresse,
   prouve qu'elle appartient à la personne ; le PSA crée alors le compte Authentik
   (groupe « Support - clients » et groupe du client) et la renvoie sur la page
   d'Authentik où elle choisit son mot de passe, puis enrôle sa double authentification.

Anti-spam sans captcha : pot de miel, jeton horodaté (forms.AntiSpamMixin) et limites
par adresse, par IP et globales.
"""
from datetime import timedelta

from django.conf import settings
from django.contrib import messages
from django.core import signing
from django.core.cache import cache
from django.db import transaction
from django.shortcuts import redirect, render
from django.urls import reverse
from django.utils import timezone

from clients.models import DOMAINES_PUBLICS, Contact, DomaineMail, Note, domaine_de

from . import authentik, notifications, services
from .forms import DemandeSansCompteForm, InscriptionForm
from .models import AccesPortail, InvitationPortail, Ticket
from django.utils.translation import gettext as _

ETIQUETTE = "sans-connexion"
SEL_INSCRIPTION = "portail-inscription"
DUREE_LIEN_INSCRIPTION = 24 * 3600

# Limites : par adresse et par IP sur une heure, et un plafond global de sécurité.
LIMITE_PAR_ADRESSE = 3
LIMITE_PAR_IP = 6
LIMITE_GLOBALE = 40


def adresse_ip(request):
    transmise = request.META.get("HTTP_X_FORWARDED_FOR", "")
    return (transmise.split(",")[0].strip() if transmise else "") or request.META.get("REMOTE_ADDR", "")


def _compter_ip(request, quoi):
    """Vrai si l'IP a dépassé sa limite ; sinon compte cet envoi."""
    cle = f"portail-public:{quoi}:{adresse_ip(request)}"
    n = cache.get(cle, 0)
    if n >= LIMITE_PAR_IP:
        return True
    cache.set(cle, n + 1, 3600)
    return False


def identifier(email):
    """Qui écrit ? Renvoie (contact, client, explication) d'après l'adresse mail.

    Le contact n'est retenu que s'il est le seul à porter l'adresse.
    """
    contacts = list(Contact.objects.filter(email__iexact=email).prefetch_related("clients")[:2])
    par_domaine = DomaineMail.client_pour(email)
    if len(contacts) == 1:
        contact = contacts[0]
        clients = list(contact.clients.all())
        client = par_domaine if par_domaine in clients else (clients[0] if clients else par_domaine)
        return contact, client, (_("adresse reconnue : contact %(contact)s") % {"contact": contact})
    if par_domaine:
        return None, par_domaine, ((_("domaine %(domaine_de)s reconnu : %(nom)s (%(code_client)s)") % {"domaine_de": domaine_de(email), "nom": par_domaine.nom, "code_client": par_domaine.code_client}))
    return None, None, _("adresse inconnue : client à qualifier")


# --- Signaler un incident sans se connecter ---------------------------------------

def demande_sans_compte(request):
    if request.user.is_authenticated and hasattr(request.user, "acces_portail"):
        return redirect("portail_nouveau")
    form = DemandeSansCompteForm(request.POST or None, request.FILES or None)
    if request.method == "POST" and form.is_valid():
        d = form.cleaned_data
        email = d["email"].lower()
        depuis = timezone.now() - timedelta(hours=1)
        recents = Ticket.objects.filter(etiquettes__contains=ETIQUETTE, cree_le__gte=depuis)
        if (recents.filter(demandeur_email__iexact=email).count() >= LIMITE_PAR_ADRESSE
                or recents.count() >= LIMITE_GLOBALE or _compter_ip(request, "demande")):
            form.add_error(None, _("Nous avons déjà reçu plusieurs demandes à l'instant. Pour une urgence, "
                                 "appelez-nous ; sinon, réessayez dans une heure."))
        else:
            t = _creer_ticket_sans_compte(form, email)
            request.session["portail_demande_envoyee"] = {"reference": t.reference, "email": email}
            return redirect("portail_sans_compte_envoyee")
    return render(request, "support/portail/sans_compte.html", {"form": form})


def _creer_ticket_sans_compte(form, email):
    d = form.cleaned_data
    contact, client, explication = identifier(email)
    champs = form.champs_ticket()
    champs["etiquettes"] = ", ".join(filter(None, [ETIQUETTE, champs.get("etiquettes")]))
    signature = [f"Demande déposée sur le portail sans connexion par {d['nom']} <{email}>."]
    if d["telephone"]:
        signature.append((_("Téléphone : %(valeur)s") % {"valeur": d['telephone']}))
    if d["entreprise"]:
        signature.append((_("Entreprise indiquée : %(valeur)s") % {"valeur": d['entreprise']}))
    description = d["description"].rstrip() + "\n\n--\n" + "\n".join(signature)
    t = services.creer_ticket(
        sujet=d["sujet"], description=description, client=client, demandeur=contact, demandeur_email=email,
        canal=Ticket.Canal.PORTAIL, fichiers=d["fichiers"], **champs)
    services.evenement(t, (_("Déposée sans connexion ; %(explication)s.") % {"explication": explication}))
    form.apres_creation(t, connecte=False)
    return t


def demande_envoyee(request):
    envoi = request.session.get("portail_demande_envoyee")
    if not envoi:
        return redirect("portail_sans_compte")
    return render(request, "support/portail/sans_compte_envoyee.html", {
        "envoi": envoi, "inscription": inscription_ouverte()})


# --- Créer son compte -------------------------------------------------------------

def inscription_ouverte():
    return settings.SUPPORT_OIDC_ACTIVE and authentik.configure()


def eligible(email):
    """(contact, client) si cette adresse peut créer son compte, sinon None.

    Contact connu (seul à porter l'adresse) et pas coupé, ou domaine de client à inscription libre.
    """
    contacts = list(Contact.objects.filter(email__iexact=email)[:2])
    if len(contacts) > 1:
        return None
    contact = contacts[0] if contacts else None
    if contact and (contact.parti or AccesPortail.objects.filter(contact=contact, actif=False).exists()):
        return None  # accès coupé, ou départ constaté (annuaire du client)
    domaine = DomaineMail.objects.filter(domaine=domaine_de(email)).select_related("client").first()
    if contact:
        return contact, (domaine.client if domaine else contact.clients.first())
    if domaine and domaine.inscription and domaine.domaine not in DOMAINES_PUBLICS:
        return None, domaine.client
    return None


def inscription(request):
    if request.user.is_authenticated and hasattr(request.user, "acces_portail"):
        return redirect("portail_accueil")
    form = InscriptionForm(request.POST or None)
    if request.method == "POST" and inscription_ouverte() and form.is_valid():
        d = form.cleaned_data
        email = d["email"].lower()
        cle = f"portail-public:inscription:{email}"
        if cache.get(cle, 0) >= LIMITE_PAR_ADRESSE or _compter_ip(request, "inscription"):
            form.add_error(None, _("Plusieurs demandes viennent d'être faites pour cette adresse. "
                                 "Regardez votre boîte mail ou réessayez dans une heure."))
        else:
            cache.set(cle, cache.get(cle, 0) + 1, 3600)
            if eligible(email):
                jeton = signing.dumps({"e": email, "p": d["prenom"], "n": d["nom"]}, salt=SEL_INSCRIPTION)
                lien = request.build_absolute_uri(reverse("portail_inscription_confirmer", args=[jeton]))
                notifications.lien_inscription(email, d["prenom"], lien)
            else:
                notifications.inscription_non_reconnue(email, d["prenom"])
            # Même réponse dans les deux cas : la page ne dit pas quelles adresses nous connaissons.
            request.session["portail_inscription_email"] = email
            return redirect("portail_inscription_envoyee")
    return render(request, "support/portail/inscription.html", {"form": form, "ouverte": inscription_ouverte()})


def inscription_envoyee(request):
    email = request.session.get("portail_inscription_email")
    if not email:
        return redirect("portail_inscription")
    return render(request, "support/portail/inscription_envoyee.html", {"email": email})


def inscription_confirmer(request, jeton):
    """Ouvert depuis le mail. Le compte n'est créé qu'au clic sur le bouton (POST) : les
    antivirus de messagerie qui ouvrent les liens à l'avance ne déclenchent rien."""
    try:
        donnees = signing.loads(jeton, salt=SEL_INSCRIPTION, max_age=DUREE_LIEN_INSCRIPTION)
    except signing.BadSignature:
        return render(request, "support/portail/inscription_confirmer.html", {"expire": True}, status=400)
    email = donnees["e"]
    droit = eligible(email)
    if not droit or not inscription_ouverte():
        return render(request, "support/portail/inscription_confirmer.html", {"refuse": True}, status=403)
    if request.method != "POST":
        return render(request, "support/portail/inscription_confirmer.html", {
            "email": email, "prenom": donnees["p"], "nom": donnees["n"],
            "existant": droit[0] is not None and AccesPortail.objects.filter(contact=droit[0]).exists()})
    contact, client = droit
    try:
        lien = creer_compte(email, donnees["p"], donnees["n"], contact, client)
    except authentik.ErreurAuthentik:
        messages.error(request, _("La création du compte n'a pas abouti. Réessayez dans un instant ; "
                                "si cela persiste, écrivez-nous."))
        return redirect("portail_inscription_confirmer", jeton=jeton)
    return redirect(lien)


def creer_compte(email, prenom, nom, contact, client):
    """Contact (créé si besoin), compte Authentik, groupes, trace. Renvoie le lien de mot de passe."""
    with transaction.atomic():
        nouveau = contact is None
        if nouveau:
            contact = Contact.objects.create(prenom=prenom[:100], nom=nom[:100], email=email)
        if client and not contact.clients.filter(pk=client.pk).exists() and (nouveau or not contact.clients.exists()):
            contact.clients.add(client)
    compte, lien = authentik.inviter(contact)
    invitation, cree = InvitationPortail.objects.get_or_create(
        contact=contact, defaults={"compte_authentik": compte, "envoyee_le": timezone.now()})
    if not cree:
        invitation.compte_authentik = compte
        invitation.envoyee_le = timezone.now()
        invitation.save(update_fields=["compte_authentik", "envoyee_le"])
    if cree:
        for c in contact.clients.all():
            Note.objects.create(client=c, date=timezone.localdate(), type=Note.Type.AUTRE,
                                texte=f"{contact} ({email}) a créé son compte sur le portail support"
                                      f"{' (nouveau contact)' if nouveau else ''}.")
    return lien
