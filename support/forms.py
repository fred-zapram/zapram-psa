"""Formulaires du support (écrans de travail et portail)."""
import re
import time

from django import forms
from django.conf import settings
from django.utils import timezone
from django.contrib.auth.models import User
from django.db.models import Value
from django.db.models.functions import Coalesce
from django.core import signing

from clients.models import Client, Contact, Contrat, Site
from espace.forms import Disposition

from .models import Article, Categorie, Message, Niveau, Probleme, ProfilAgent, SaisieTemps, Ticket


class FichiersMultiples(forms.ClearableFileInput):
    allow_multiple_selected = True


class ChampFichiers(forms.FileField):
    def __init__(self, *args, **kwargs):
        kwargs.setdefault("widget", FichiersMultiples(attrs={"multiple": True}))
        kwargs.setdefault("required", False)
        super().__init__(*args, **kwargs)

    def clean(self, data, initial=None):
        if isinstance(data, (list, tuple)):
            return [super(ChampFichiers, self).clean(d, initial) for d in data if d]
        return [super().clean(data, initial)] if data else []


def equipe():
    return User.objects.filter(is_active=True, is_staff=True).order_by("first_name", "username")


def equipe_par_niveau():
    """L'équipe, niveau 2 d'abord : ce sont eux qu'on cherche quand on escalade."""
    return equipe().annotate(niv=Coalesce("profil_support__niveau", Value(Niveau.N1))).order_by(
        "-niv", "first_name", "username")


def nom_agent(u):
    nom = u.get_full_name() or u.username
    return f"{nom} · niveau 2" if getattr(u, "niv", None) == Niveau.N2 else nom


def devis_du_client(client):
    from commercial.models import Proposition
    if not client:
        return Proposition.objects.none()
    return Proposition.objects.filter(opportunite__client=client).order_by("-cree_le")


def libelle_devis(p):
    return f"{p.numero} · {p.objet}" if p.objet else p.numero


class _ChampsEquipe:
    """Réglages communs des champs d'équipe et de devis des formulaires de ticket."""
    def _regler_equipe(self, client):
        if "assigne" in self.fields:
            self.fields["assigne"].queryset = equipe()
        if "intervenants" in self.fields:
            self.fields["intervenants"].queryset = equipe()
            self.fields["intervenants"].widget.attrs["size"] = 3
        if "devis" in self.fields:
            self.fields["devis"].queryset = devis_du_client(client)
            self.fields["devis"].label_from_instance = libelle_devis


class TicketForm(_ChampsEquipe, Disposition, forms.ModelForm):
    fichiers = ChampFichiers(label="Pièces jointes")

    class Meta:
        model = Ticket
        fields = ["client", "demandeur", "site", "sujet", "description", "canal", "type", "categorie",
                  "priorite", "statut", "assigne", "intervenants", "etiquettes", "devis", "contrat", "facturable"]
        widgets = {"description": forms.Textarea(attrs={"rows": 6})}
    sections = [
        ("Demande", [("client", "demandeur"), ("sujet",), ("description",), ("fichiers",)]),
        ("Classement", [("canal", "type"), ("categorie", "priorite"), ("statut", "etiquettes"),
                        ("site", "devis")]),
        ("Équipe", [("assigne", "intervenants")]),
        ("Facturation", [("contrat",), ("facturable",)]),
    ]

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["client"].queryset = Client.objects.order_by("nom")
        self.fields["categorie"].queryset = Categorie.objects.select_related("parent")
        client = self.initial.get("client") or (self.instance.client_id if self.instance.pk else None)
        if self.data.get("client"):
            client = self.data.get("client")
        self._regler_equipe(client if client else None)
        if client:
            self.fields["demandeur"].queryset = Contact.objects.filter(clients=client)
            self.fields["site"].queryset = Site.objects.filter(client=client)
        limiter_contrats(self.fields["contrat"], client, self.instance.contrat_id)
        if not self.instance.pk:
            self.fields["contrat"].help_text = "Vide : le contrat de support en cours du client est choisi d'office."
        if self.instance.pk:
            del self.fields["fichiers"]
            self.sections = [(t, [r for r in rangs if r != ("fichiers",)]) for t, rangs in self.sections]

    def clean(self):
        donnees = super().clean()
        client, demandeur, site = donnees.get("client"), donnees.get("demandeur"), donnees.get("site")
        if demandeur and client and not demandeur.clients.filter(pk=client.pk).exists():
            self.add_error("demandeur", "Ce contact n'est pas rattaché à ce client.")
        if site and client and site.client_id != client.pk:
            self.add_error("site", "Ce site appartient à un autre client.")
        contrat = donnees.get("contrat")
        if contrat and (not client or contrat.client_id != client.pk):
            donnees["contrat"] = None  # client changé : le contrat de support du nouveau client est repris
        return donnees


def limiter_contrats(champ, client, actuel=None):
    """Contrats en cours du client, plus le contrat déjà rattaché (même échu, ou d'un client qu'on vient de
    changer : clean() le retire alors). Libellé court : type, intitulé, période."""
    from django.db.models import Q
    jour = timezone.localdate()
    filtre = Q(client=client) & (Q(fin__isnull=True) | Q(fin__gte=jour)) if client else Q(pk__in=[])
    if actuel:
        filtre |= Q(pk=actuel)
    champ.queryset = Contrat.objects.filter(filtre).order_by("debut")
    champ.empty_label = "Aucun contrat"
    champ.label_from_instance = lambda c: (c.intitule or c.get_type_display()) + (
        f" · jusqu'au {c.fin:%d/%m/%Y}" if c.fin else "")


class ProprietesForm(_ChampsEquipe, Disposition, forms.ModelForm):
    """Panneau latéral de la fiche ticket : modification rapide."""
    class Meta:
        model = Ticket
        fields = ["statut", "priorite", "type", "categorie", "etiquettes", "devis", "contrat", "facturable"]

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self._regler_equipe(self.instance.client_id)
        limiter_contrats(self.fields["contrat"], self.instance.client_id, self.instance.contrat_id)
        self.fields["contrat"].help_text = ""
        self.fields["facturable"].help_text = "Sans contrat ou forfait épuisé : temps facturé en fin de mois."
        if self.instance.type != Ticket.Type.CHANGEMENT and not self.instance.devis_id:
            del self.fields["devis"]  # proposé seulement pour une demande de changement

    def clean_contrat(self):
        contrat = self.cleaned_data.get("contrat")
        if contrat and contrat.client_id != self.instance.client_id:
            raise forms.ValidationError("Ce contrat appartient à un autre client.")
        return contrat


class AssignationForm(forms.Form):
    """Responsable du ticket, choisi dans le panneau Équipe."""
    assigne = forms.ModelChoiceField(queryset=User.objects.none(), label="Assigné à", required=False,
                                     empty_label="Personne", widget=forms.Select(attrs={"class": "champ"}))

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["assigne"].queryset = equipe_par_niveau()
        self.fields["assigne"].label_from_instance = nom_agent


class IntervenantForm(forms.Form):
    """Ajouter un collègue au ticket."""
    intervenant = forms.ModelChoiceField(queryset=User.objects.none(), label="Ajouter un intervenant",
                                         widget=forms.Select(attrs={"class": "champ"}))

    def __init__(self, *args, ticket=None, **kwargs):
        super().__init__(*args, **kwargs)
        deja = [u.pk for u in ticket.equipe()] if ticket else []
        self.fields["intervenant"].queryset = equipe().exclude(pk__in=deja)
        self.fields["intervenant"].label_from_instance = lambda u: u.get_full_name() or u.username


class EscaladeForm(forms.Form):
    """Passer la main au niveau 2, avec le motif lu par celui qui reprend."""
    vers = forms.ModelChoiceField(queryset=User.objects.none(), label="Transmettre à",
                                  widget=forms.Select(attrs={"class": "champ"}))
    motif = forms.CharField(label="Ce qui bloque, ce qui a été tenté", max_length=2000,
                            widget=forms.Textarea(attrs={"class": "champ", "rows": 3}))

    def __init__(self, *args, ticket=None, **kwargs):
        super().__init__(*args, **kwargs)
        qs = equipe_par_niveau()
        if ticket and ticket.assigne_id:
            qs = qs.exclude(pk=ticket.assigne_id)
        self.fields["vers"].queryset = qs
        self.fields["vers"].label_from_instance = nom_agent
        premier = qs.first()
        if premier is not None and getattr(premier, "niv", None) == Niveau.N2:
            self.fields["vers"].initial = premier.pk


class CommercialForm(forms.Form):
    """Demande de changement hors contrat : passer au commercial du client, avec une note."""
    note = forms.CharField(label="Note pour le commercial", required=False, max_length=2000,
                           widget=forms.Textarea(attrs={"class": "champ", "rows": 2,
                                                        "placeholder": "Budget évoqué, délai, interlocuteur…"}))


class RetourNiveau1Form(forms.Form):
    vers = forms.ModelChoiceField(queryset=User.objects.none(), label="Rendre à", required=False,
                                  empty_label="Garder l'assigné actuel", widget=forms.Select(attrs={"class": "champ"}))

    def __init__(self, *args, ticket=None, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["vers"].queryset = equipe()
        self.fields["vers"].label_from_instance = lambda u: u.get_full_name() or u.username


class ReponseForm(forms.Form):
    texte = forms.CharField(required=False, widget=forms.Textarea(attrs={"rows": 7, "class": "champ"}))
    interne = forms.BooleanField(required=False)
    statut = forms.ChoiceField(choices=[("", "Ne pas changer")] + list(Ticket.Statut.choices), required=False,
                               widget=forms.Select(attrs={"class": "champ"}))
    temps_min = forms.IntegerField(min_value=0, max_value=1440, required=False,
                                   widget=forms.NumberInput(attrs={"class": "champ", "placeholder": "min",
                                                                   "inputmode": "numeric"}))
    mode = forms.ChoiceField(choices=SaisieTemps.Mode.choices, initial=SaisieTemps.Mode.DISTANCE,
                             widget=forms.Select(attrs={"class": "champ"}))
    fichiers = ChampFichiers()

    def clean(self):
        d = super().clean()
        # Sans texte, la soumission doit au moins arrêter le chrono ou changer le statut.
        termine = d.get("statut") in (Ticket.Statut.RESOLU, Ticket.Statut.FERME)
        if not (d.get("texte") or "").strip() and not d.get("fichiers") and not self.data.get("chrono") \
                and not termine:
            self.add_error("texte", "Écrivez un message (sans message, seuls « Résolu », « Fermé » ou l'arrêt "
                                    "du chrono sont possibles).")
        return d


class TempsForm(Disposition, forms.ModelForm):
    class Meta:
        model = SaisieTemps
        fields = ["date", "mode", "duree_reelle_min", "facturable", "description"]
    rangs = [("date", "mode", "duree_reelle_min"), ("description",), ("facturable",)]


class ArticleForm(Disposition, forms.ModelForm):
    class Meta:
        model = Article
        fields = ["titre", "rubrique", "resume", "contenu", "mots_cles", "statut", "visibilite"]
        widgets = {"contenu": forms.Textarea(attrs={"rows": 14})}
    rangs = [("titre",), ("rubrique", "statut", "visibilite"), ("resume",), ("contenu",), ("mots_cles",)]


# --- Portail -------------------------------------------------------------------

# Urgence vue par le client → priorité du ticket (support.models.Priorite).
URGENCES = [("1", "Pas pressé, une question"), ("2", "Gênant, mais je peux travailler"),
            ("3", "Je suis bloqué"), ("4", "Panne générale : plusieurs personnes sont bloquées")]
URGENCE_PANNE_GENERALE = "4"


class IncidentForm(forms.Form):
    """Signaler un incident (au sens ITIL : quelque chose qui ne marche pas, ou plus).

    Commun au portail connecté et à la demande déposée sans connexion.
    """
    sujet = forms.CharField(max_length=200, label="En quelques mots",
                            widget=forms.TextInput(attrs={"class": "champ", "autocomplete": "off",
                                                          "placeholder": "Ex. : l'imprimante du bureau ne répond plus"}))
    categorie = forms.ModelChoiceField(queryset=Categorie.objects.filter(visible_portail=True), required=False,
                                      label="Domaine", empty_label="Je ne sais pas",
                                      widget=forms.Select(attrs={"class": "champ"}))
    urgence = forms.ChoiceField(choices=URGENCES, initial="2", widget=forms.RadioSelect, label="Urgence")
    description = forms.CharField(label="Ce qui se passe", max_length=20000, widget=forms.Textarea(attrs={
        "class": "champ", "rows": 7,
        "placeholder": "Depuis quand ? Sur quel appareil ? Un message d'erreur ? Une capture d'écran aide beaucoup."}))
    fichiers = ChampFichiers(label="Captures ou fichiers")
    id_distance = forms.CharField(
        label="Votre ID de prise en main", max_length=40, required=False,
        widget=forms.TextInput(attrs={"class": "champ", "autocomplete": "off", "spellcheck": "false",
                                      "inputmode": "numeric", "placeholder": "123 456 789"}))
    outil_distance = forms.ChoiceField(label="Logiciel", required=False,
                                       widget=forms.Select(attrs={"class": "champ"}))

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        # Ces champs n'existent que si un logiciel de prise en main (RustDesk, TeamViewer, AnyDesk)
        # est activé dans la Marketplace et proposé sur le portail.
        from prise_en_main.outils import actifs
        self.outils_distance = [c for c in actifs() if c.reglage("portail")]
        if not self.outils_distance:
            del self.fields["id_distance"], self.fields["outil_distance"]
            return
        noms = [c.nom for c in self.outils_distance]
        self.fields["outil_distance"].choices = [(c.code, c.nom) for c in self.outils_distance]
        self.fields["outil_distance"].initial = self.outils_distance[0].code
        if len(noms) == 1:
            self.fields["id_distance"].label = f"Votre ID {noms[0]}"
        logiciel = noms[0] if len(noms) == 1 else "votre logiciel (" + ", ".join(noms) + ")"
        self.fields["id_distance"].help_text = (
            f"Si nous devons voir votre écran : ouvrez {logiciel} et recopiez le numéro affiché sous « ID ». "
            "Ne donnez jamais votre mot de passe ici.")

    def clean(self):
        donnees = super().clean()
        valeur = (donnees.get("id_distance") or "").strip()
        if valeur:
            from prise_en_main.models import normaliser_id
            codes = [c.code for c in self.outils_distance]
            outil = donnees.get("outil_distance") if donnees.get("outil_distance") in codes else codes[0]
            donnees["outil_distance"] = outil
            try:
                donnees["id_distance"] = normaliser_id(valeur, outil, chiffres_seuls=True)
            except forms.ValidationError as e:
                self.add_error("id_distance", e)
        return donnees

    def apres_creation(self, ticket, *, connecte):
        """Suites d'une demande enregistrée : poste de prise en main donné par la personne."""
        if getattr(self, "outils_distance", None) and self.cleaned_data.get("id_distance"):
            from prise_en_main.services import poste_depuis_portail
            poste_depuis_portail(ticket, self.cleaned_data["id_distance"], self.cleaned_data["outil_distance"],
                                 connecte=connecte)

    def champs_ticket(self):
        """Priorité, type et étiquettes du ticket selon l'urgence choisie."""
        urgence = self.cleaned_data["urgence"]
        champs = {"priorite": int(urgence), "type": Ticket.Type.INCIDENT,
                  "categorie": self.cleaned_data.get("categorie")}
        if urgence == URGENCE_PANNE_GENERALE:
            champs["etiquettes"] = "panne-generale"
        return champs


class DemandePortailForm(IncidentForm):
    client = forms.ModelChoiceField(queryset=Client.objects.none(), label="Pour", required=False,
                                    widget=forms.Select(attrs={"class": "champ"}))

    def __init__(self, *args, clients=None, **kwargs):
        super().__init__(*args, **kwargs)
        clients = clients or Client.objects.none()
        self.fields["client"].queryset = clients
        if clients.count() <= 1:
            self.fields["client"].widget = forms.HiddenInput()
            self.fields["client"].initial = clients.first()
        else:
            self.fields["client"].required = True


class AntiSpamMixin(forms.Form):
    """Pot de miel et jeton horodaté signé : écarte les robots sans gêner les personnes
    (pas de captcha). Les limites par adresse et par IP sont dans support.public."""
    site_internet = forms.CharField(required=False, label="Laissez ce champ vide", widget=forms.TextInput(attrs={
        "autocomplete": "off", "tabindex": "-1"}))
    jeton = forms.CharField(widget=forms.HiddenInput)

    DELAI_MIN_S = 3
    DELAI_MAX_S = 6 * 3600

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        if not self.is_bound:
            self.fields["jeton"].initial = signing.Signer(salt="portail-public").sign(str(int(time.time())))

    def clean(self):
        donnees = super().clean()
        if donnees.get("site_internet"):
            raise forms.ValidationError("Envoi refusé.", code="robot")
        try:
            age = time.time() - int(signing.Signer(salt="portail-public").unsign(donnees.get("jeton") or ""))
        except (signing.BadSignature, ValueError):
            age = None
        if age is None or age > self.DELAI_MAX_S:
            raise forms.ValidationError("La page a expiré. Rechargez-la et renvoyez votre demande.", code="jeton")
        if age < self.DELAI_MIN_S:
            raise forms.ValidationError("Envoi trop rapide. Patientez quelques secondes et renvoyez.", code="rapide")
        return donnees


class DemandeSansCompteForm(AntiSpamMixin, IncidentForm):
    """Demande déposée sans se connecter : on reconnaît la personne à son adresse mail."""
    email = forms.EmailField(label="Votre adresse mail", max_length=254, widget=forms.EmailInput(attrs={
        "class": "champ", "autocomplete": "email", "placeholder": "prenom.nom@entreprise.fr"}),
        help_text="Celle de votre travail : elle nous dit pour quelle entreprise vous écrivez. "
                  "Nos réponses arrivent à cette adresse.")
    nom = forms.CharField(label="Prénom et nom", max_length=150, widget=forms.TextInput(attrs={
        "class": "champ", "autocomplete": "name"}))
    telephone = forms.CharField(label="Téléphone pour vous rappeler", max_length=30, required=False,
                                widget=forms.TextInput(attrs={"class": "champ", "autocomplete": "tel",
                                                              "inputmode": "tel"}))
    entreprise = forms.CharField(label="Entreprise", max_length=150, required=False,
                                 widget=forms.TextInput(attrs={"class": "champ", "autocomplete": "organization"}))
    MAX_FICHIERS = 3

    def clean_description(self):
        texte = self.cleaned_data["description"]
        if len(re.findall(r"https?://", texte)) > 5:
            raise forms.ValidationError("Trop de liens dans le message : retirez-en quelques-uns.")
        return texte

    def clean_fichiers(self):
        fichiers = self.cleaned_data["fichiers"]
        if len(fichiers) > self.MAX_FICHIERS:
            raise forms.ValidationError(f"{self.MAX_FICHIERS} fichiers au plus sans connexion.")
        return fichiers


class InscriptionForm(AntiSpamMixin):
    email = forms.EmailField(label="Votre adresse mail professionnelle", max_length=254, widget=forms.EmailInput(
        attrs={"class": "champ", "autocomplete": "email", "placeholder": "prenom.nom@entreprise.fr"}))
    prenom = forms.CharField(label="Prénom", max_length=100, widget=forms.TextInput(attrs={
        "class": "champ", "autocomplete": "given-name"}))
    nom = forms.CharField(label="Nom", max_length=100, widget=forms.TextInput(attrs={
        "class": "champ", "autocomplete": "family-name"}))


class MessagePortailForm(forms.Form):
    texte = forms.CharField(label="Votre message", widget=forms.Textarea(attrs={"class": "champ", "rows": 5}))
    fichiers = ChampFichiers(label="Fichiers")


class SatisfactionForm(forms.Form):
    note = forms.TypedChoiceField(choices=Ticket.Satisfaction.choices, coerce=int)
    commentaire = forms.CharField(required=False, max_length=1000,
                                  widget=forms.Textarea(attrs={"class": "champ", "rows": 3}))


TYPES_MESSAGE_VISIBLES = (Message.Type.REPONSE, Message.Type.CLIENT)


# --- Portail : demandes de changement ------------------------------------------

def _texte(**attrs):
    return forms.TextInput(attrs={"class": "champ", **attrs})


def _zone(rows=3, **attrs):
    return forms.Textarea(attrs={"class": "champ", "rows": rows, **attrs})


class ChangementForm(forms.Form):
    """Base des demandes de changement : chaque sous-classe décrit un formulaire du portail.

    `rangs` donne la disposition ; `sujet()` et `description()` fabriquent le ticket.
    """
    code = ""
    titre = ""
    intro = ""
    etiquette = ""
    rangs = ()

    client = forms.ModelChoiceField(queryset=Client.objects.none(), label="Pour", required=False,
                                    widget=forms.Select(attrs={"class": "champ"}))
    remarques = forms.CharField(label="Autre chose à savoir ?", required=False, widget=_zone(3))

    def __init__(self, *args, clients=None, **kwargs):
        super().__init__(*args, **kwargs)
        clients = clients if clients is not None else Client.objects.none()
        self.fields["client"].queryset = clients
        if clients.count() <= 1:
            self.fields["client"].widget = forms.HiddenInput()
            self.fields["client"].initial = clients.first()
        else:
            self.fields["client"].required = True

    def blocs(self):
        return [[self[n] for n in (r if isinstance(r, tuple) else (r,))] for r in self.rangs]

    def lignes(self):
        """(libellé, valeur lisible) des champs remplis, dans l'ordre du formulaire."""
        noms = [n for r in self.rangs for n in (r if isinstance(r, tuple) else (r,))]
        for nom in noms:
            champ = self.fields[nom]
            if nom == "client":
                continue
            v = self.cleaned_data.get(nom)
            if v in (None, "", [], False):
                continue
            if isinstance(champ, forms.MultipleChoiceField):
                v = ", ".join(str(dict(champ.choices).get(x, x)) for x in v)
            elif isinstance(champ, forms.ChoiceField):
                v = dict(champ.choices).get(v, v)
            elif isinstance(champ, forms.BooleanField):
                v = "oui"
            elif hasattr(v, "strftime"):
                v = v.strftime("%d/%m/%Y")
            yield champ.label, v

    def description(self, contact):
        corps = [f"{self.titre}, demandée sur le portail par {contact}.", ""]
        for libelle, valeur in self.lignes():
            valeur = str(valeur)
            corps.append(f"{libelle} :\n{valeur}" if "\n" in valeur else f"{libelle} : {valeur}")
        return "\n".join(corps)


MATERIEL = [("ordinateur", "Ordinateur"), ("telephone", "Téléphone"), ("ecran", "Écran et accessoires"),
            ("badge", "Badge ou clés")]


class ArriveeForm(ChangementForm):
    code, etiquette = "arrivee", "onboarding"
    titre = "Arrivée d'un collaborateur"
    intro = "Nous préparons ses accès, sa messagerie et son matériel pour son premier jour."
    prenom = forms.CharField(label="Prénom", max_length=100, widget=_texte(autocomplete="off"))
    nom = forms.CharField(label="Nom", max_length=100, widget=_texte(autocomplete="off"))
    poste = forms.CharField(label="Poste ou service", max_length=150, required=False, widget=_texte())
    date = forms.DateField(label="Premier jour", widget=forms.DateInput(attrs={"class": "champ", "type": "date"}))
    email = forms.CharField(label="Adresse mail souhaitée", max_length=200, required=False,
                            widget=_texte(placeholder="prenom.nom@entreprise.fr"))
    comme = forms.CharField(label="Mêmes accès que", max_length=150, required=False,
                            widget=_texte(placeholder="Un collègue qui a les mêmes besoins"))
    materiel = forms.MultipleChoiceField(label="Matériel à prévoir", choices=MATERIEL, required=False,
                                         widget=forms.CheckboxSelectMultiple)
    applications = forms.CharField(label="Logiciels et accès", required=False,
                                   widget=_zone(3, placeholder="Messagerie, logiciel métier, dossiers partagés…"))
    rangs = ("client", ("prenom", "nom"), ("poste", "date"), ("email", "comme"), "materiel", "applications",
             "remarques")

    def sujet(self):
        d = self.cleaned_data
        return f"Arrivée de {d['prenom']} {d['nom']} le {d['date']:%d/%m/%Y}"


class DepartForm(ChangementForm):
    code, etiquette = "depart", "offboarding"
    titre = "Départ d'un collaborateur"
    intro = "Nous coupons ses accès au bon moment et mettons ses données de côté."
    MAILS = [("transferer", "Transférer les nouveaux mails à un collègue"),
             ("conserver", "Conserver la boîte, sans transfert"), ("supprimer", "Supprimer la boîte")]
    personne = forms.CharField(label="Collaborateur qui part", max_length=200, widget=_texte(autocomplete="off"))
    date = forms.DateField(label="Dernier jour", widget=forms.DateInput(attrs={"class": "champ", "type": "date"}))
    mails = forms.ChoiceField(label="Sa boîte mail", choices=MAILS, initial="transferer",
                              widget=forms.RadioSelect)
    destinataire = forms.CharField(label="Fichiers et mails à confier à", max_length=200, required=False,
                                   widget=_texte(placeholder="Nom du collègue"))
    materiel = forms.CharField(label="Matériel à récupérer", required=False,
                               widget=_zone(2, placeholder="Ordinateur portable, téléphone, badge…"))
    rangs = ("client", ("personne", "date"), "mails", "destinataire", "materiel", "remarques")

    def sujet(self):
        d = self.cleaned_data
        return f"Départ de {d['personne']} le {d['date']:%d/%m/%Y}"


class ApplicationForm(ChangementForm):
    code, etiquette = "application", "application"
    titre = "Demande d'application"
    intro = "Un logiciel, une licence ou un accès à installer : dites-nous pour qui et pourquoi."
    application = forms.CharField(label="Application ou service", max_length=200,
                                  widget=_texte(placeholder="Ex. : Adobe Acrobat, accès au logiciel de paie"))
    pour = forms.CharField(label="Pour qui", max_length=200, required=False,
                           widget=_texte(placeholder="Vous, un collègue, toute l'équipe…"))
    motif = forms.CharField(label="À quoi va-t-elle servir ?", widget=_zone(3))
    souhaitee = forms.DateField(label="Souhaitée pour le", required=False,
                                widget=forms.DateInput(attrs={"class": "champ", "type": "date"}))
    licence = forms.BooleanField(label="Nous avons déjà une licence", required=False,
                                 widget=forms.CheckboxInput(attrs={"class": "case"}))
    rangs = ("client", "application", ("pour", "souhaitee"), "motif", "licence", "remarques")

    def sujet(self):
        return f"Demande d'application : {self.cleaned_data['application']}"


FORMULAIRES_CHANGEMENT = {f.code: f for f in (ArriveeForm, DepartForm, ApplicationForm)}
# Arrivée et départ touchent aux comptes des collègues : réservés aux managers.
CHANGEMENTS_MANAGER = {"arrivee", "depart"}


class ProfilAgentForm(forms.ModelForm):
    class Meta:
        model = ProfilAgent
        fields = ["page_rdv_support", "niveau"]
        widgets = {"page_rdv_support": forms.TextInput(attrs={"class": "champ",
                                                              "placeholder": "prenomnom/support-15min"}),
                   "niveau": forms.Select(attrs={"class": "champ"})}

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["niveau"].required = False

    def clean_niveau(self):
        return self.cleaned_data.get("niveau") or self.instance.niveau or Niveau.N1

    def clean_page_rdv_support(self):
        v = self.cleaned_data["page_rdv_support"].strip()
        for prefixe in ("https://", "http://"):
            v = v.removeprefix(prefixe)
        base = (settings.CALDIY_URL or "").removeprefix("https://").removeprefix("http://").rstrip("/")
        if base and v.startswith(base):
            v = v[len(base):]
        v = v.strip("/")
        if v and not re.fullmatch(r"[\w.-]+(/[\w.-]+)?", v):
            raise forms.ValidationError("Indiquez la fin de l'adresse, par exemple « prenomnom/support-15min ».")
        return v


# --- Problèmes ------------------------------------------------------------------------------------

class ProblemeForm(Disposition, forms.ModelForm):
    """Création d'un problème, souvent depuis une répétition repérée (incidents cochés)."""
    tickets = forms.ModelMultipleChoiceField(
        queryset=Ticket.objects.none(), required=False, label="Incidents à rattacher",
        widget=forms.CheckboxSelectMultiple)

    class Meta:
        model = Probleme
        fields = ["titre", "symptome", "priorite", "categorie", "responsable"]
        widgets = {"symptome": forms.Textarea(attrs={"rows": 3})}

    rangs = [("titre",), ("symptome",), ("priorite", "categorie", "responsable")]  # incidents : liste à part

    def __init__(self, *args, candidats=(), **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["responsable"].queryset = equipe()
        ids = [t.pk for t in candidats]
        self.fields["tickets"].queryset = Ticket.objects.filter(pk__in=ids).select_related("client").order_by("numero")
        self.fields["tickets"].label_from_instance = lambda t: (
            f"{t.reference} · {t.sujet}" + (f" ({t.client.nom})" if t.client_id else ""))


class SuiviProblemeForm(Disposition, forms.ModelForm):
    """Fiche problème : analyse, cause, contournement."""
    class Meta:
        model = Probleme
        fields = ["statut", "priorite", "categorie", "responsable", "symptome", "cause", "contournement"]
        widgets = {f: forms.Textarea(attrs={"rows": 3}) for f in ("symptome", "cause", "contournement")}

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["responsable"].queryset = equipe()
        # La résolution passe par le bouton « Résoudre », qui propose de résoudre aussi les incidents.
        self.fields["statut"].choices = [c for c in Probleme.Statut.choices
                                         if c[0] != Probleme.Statut.RESOLU or self.instance.statut == c[0]]


class ResolutionProblemeForm(forms.Form):
    resolution = forms.CharField(label="Correction appliquée", widget=forms.Textarea(attrs={"rows": 3, "class": "champ"}))
    incidents = forms.BooleanField(required=False, initial=True,
                                   label="Résoudre aussi les incidents encore ouverts")
    message = forms.CharField(required=False, label="Message aux clients",
                              widget=forms.Textarea(attrs={"rows": 6, "class": "champ"}))
