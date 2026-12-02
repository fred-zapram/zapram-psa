"""Formulaires des écrans de travail.

Chaque formulaire déclare `rangs` : la disposition des champs, rang par rang
(un tuple = des champs côte à côte). Le gabarit `espace/_formulaire.html`
s'en sert ; les widgets reçoivent ici leurs classes et types HTML5.
"""
import re

from django import forms
from django.contrib.auth.models import User
from django.core.exceptions import ValidationError
from django.utils import timezone

from clients.models import Client, Contact, Contrat, Note, Site
from commercial.models import (Activite, Etape, LigneProposition, Opportunite, Piste,
                               Proposition)


def nom_utilisateur(u):
    return u.get_full_name() or u.username


class Disposition:
    rangs = None
    sections = None  # [(titre, [rangs])] : prioritaire sur `rangs`

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        for champ in self.fields.values():
            if isinstance(champ, forms.ModelChoiceField) and champ.queryset.model is User:
                champ.label_from_instance = nom_utilisateur
            w = champ.widget
            if isinstance(w, forms.CheckboxInput):
                w.attrs.setdefault("class", "case")
            elif isinstance(w, (forms.Select, forms.SelectMultiple)):
                w.attrs.setdefault("class", "champ")
            else:
                w.attrs.setdefault("class", "champ")
            if isinstance(champ, forms.DateField):
                w.input_type = "date"
                w.format = "%Y-%m-%d"
            if isinstance(champ, forms.DecimalField):
                w.attrs.setdefault("inputmode", "decimal")
                w.attrs.setdefault("step", "any")
            if isinstance(w, forms.Textarea) and str(w.attrs.get("rows")) == "10":
                w.attrs["rows"] = 4
            if isinstance(champ, forms.ModelChoiceField) and champ.empty_label:
                champ.empty_label = "—"
            elif isinstance(champ, forms.TypedChoiceField) and champ.choices and champ.choices[0][0] == "":
                champ.choices = [("", "—")] + list(champ.choices)[1:]

    def _rangs(self, rangs):
        return [[self[n] for n in (r if isinstance(r, (tuple, list)) else (r,))] for r in rangs]

    def blocs(self):
        if self.sections:
            return [(titre, self._rangs(r)) for titre, r in self.sections]
        return [("", self._rangs(self.rangs or list(self.fields)))]


class ClientForm(Disposition, forms.ModelForm):
    class Meta:
        model = Client
        fields = ["categorie", "statut", "nom", "code", "email", "telephone", "siren", "secteur",
                  "effectif", "duns", "compte_apple", "source", "apporteur", "responsable", "reference_externe",
                  "notes", "note_privee"]
        widgets = {"duns": forms.TextInput(attrs={"inputmode": "numeric", "placeholder": "123456789"})}
    sections = [
        ("Identité", [("categorie", "statut"), ("nom", "code"), ("email", "telephone")]),
        ("Portail support", ["domaines"]),
        ("Entreprise", [("siren", "secteur", "effectif"), ("duns", "compte_apple")]),
        ("Suivi commercial", [("source", "apporteur"), ("responsable", "reference_externe")]),
        ("Notes", ["notes"]),
        ("Note privée", ["note_privee"]),
    ]

    domaines = forms.CharField(
        label="Domaines mail", required=False, max_length=1000,
        widget=forms.TextInput(attrs={"placeholder": "duval.fr, menuiserie-duval.com", "autocomplete": "off"}),
        help_text="Séparés par des virgules. Une personne qui écrit depuis ces domaines est reconnue comme "
                  "collaborateur du client et peut créer son compte sur le portail. Jamais gmail.com, orange.fr…")

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["categorie"].required = True
        self.fields["note_privee"].widget.attrs["rows"] = 4
        # Le responsable du compte est son commercial : les demandes de changement hors contrat
        # lui arrivent dans le pipeline.
        from django.db.models import Q
        from droits.modules import utilisateurs_du_module
        champ = self.fields["responsable"]
        champ.label = "commercial"
        champ.help_text = "Reçoit dans le pipeline les demandes de changement hors contrat de ce client."
        actuel = self.instance.responsable_id if self.instance.pk else None
        champ.queryset = User.objects.filter(
            Q(pk__in=utilisateurs_du_module("commercial").values("pk")) | Q(pk=actuel)).order_by(
            "first_name", "username")
        if self.instance.pk:
            self.fields["domaines"].initial = ", ".join(self.instance.domaines_mail.values_list("domaine", flat=True))

    def clean_domaines(self):
        from clients.models import DomaineMail, normaliser_domaine
        vus, erreurs = [], []
        for brut in re.split(r"[\s,;]+", self.cleaned_data["domaines"]):
            d = normaliser_domaine(brut)
            if not d or d in vus:
                continue
            try:
                DomaineMail(domaine=d).clean()
            except ValidationError as e:
                erreurs += e.message_dict["domaine"]
                continue
            autre = DomaineMail.objects.filter(domaine=d).select_related("client").first()
            if autre and autre.client_id != self.instance.pk:
                c = autre.client
                erreurs.append(f"{d} est déjà le domaine de {c.nom} ({c.code_client}).")
                continue
            vus.append(d)
        if erreurs:
            raise ValidationError(erreurs)
        return vus

    def save(self, commit=True):
        client = super().save(commit=commit)
        if commit:
            self.enregistrer_domaines(client)
        return client

    def enregistrer_domaines(self, client):
        from clients.models import DomaineMail
        voulus = self.cleaned_data.get("domaines") or []
        client.domaines_mail.exclude(domaine__in=voulus).delete()
        for d in voulus:
            DomaineMail.objects.get_or_create(client=client, domaine=d)


class ClientCreationForm(ClientForm):
    """Nouveau client : l'adresse du siège (ou du domicile) crée le premier site."""
    adresse = forms.CharField(label="Adresse", max_length=200, required=False)
    code_postal = forms.CharField(label="Code postal", max_length=10, required=False)
    commune = forms.CharField(label="Commune", max_length=100, required=False)
    sections = ClientForm.sections[:2] + [
        ("Adresse principale", [("adresse",), ("code_postal", "commune")]),
    ] + ClientForm.sections[2:]


class NotePriveeForm(forms.ModelForm):
    """Bloc « Note privée » de la fiche, enregistré sans passer par le formulaire complet."""
    class Meta:
        model = Client
        fields = ["note_privee"]
        widgets = {"note_privee": forms.Textarea(attrs={
            "class": "champ", "rows": 5, "aria-label": "Note privée",
            "placeholder": "Ce que l'équipe doit savoir sur ce client et qui ne sort jamais du PSA."})}


class SiteForm(Disposition, forms.ModelForm):
    class Meta:
        model = Site
        fields = ["nom", "adresse", "code_postal", "commune", "distance_ar_km", "peage_ar",
                  "montagne", "notes_acces"]
    rangs = [("nom",), ("adresse",), ("code_postal", "commune"),
             ("distance_ar_km", "peage_ar"), ("montagne",), ("notes_acces",)]


class ContactForm(Disposition, forms.ModelForm):
    class Meta:
        model = Contact
        fields = ["prenom", "nom", "role", "email", "telephone", "mobile", "clients"]
        widgets = {"clients": forms.SelectMultiple(attrs={"size": 6})}
    rangs = [("prenom", "nom"), ("role",), ("email",), ("telephone", "mobile"), ("clients",)]


class ContratForm(Disposition, forms.ModelForm):
    class Meta:
        model = Contrat
        fields = ["client", "type", "intitule", "debut", "fin", "heures_incluses", "montant_ht", "taux_horaire_ht"]
    rangs = [("client",), ("type", "intitule"), ("debut", "fin"), ("heures_incluses", "montant_ht"),
             ("taux_horaire_ht",)]


class NoteForm(Disposition, forms.ModelForm):
    class Meta:
        model = Note
        fields = ["type", "date", "texte"]
        widgets = {"texte": forms.Textarea(attrs={"rows": 2, "placeholder": "Ce qui s'est dit, décidé, fait…"})}

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["date"].initial = timezone.localdate()


class PisteForm(Disposition, forms.ModelForm):
    class Meta:
        model = Piste
        fields = ["nom", "societe", "client", "contact_nom", "email", "telephone", "source",
                  "statut", "motif_ecart", "score", "besoin", "responsable"]
        widgets = {"score": forms.NumberInput(attrs={"min": 0, "max": 100, "step": 5})}
    sections = [
        ("La demande", [("nom",), ("besoin",), ("source", "score")]),
        ("Qui", [("societe", "client"), ("contact_nom",), ("email", "telephone")]),
        ("Suivi", [("statut", "responsable"), ("motif_ecart",)]),
    ]


class OpportuniteForm(Disposition, forms.ModelForm):
    class Meta:
        model = Opportunite
        fields = ["client", "intitule", "etape", "contact", "montant_ht", "montant_mensuel",
                  "probabilite", "cloture_prevue", "concurrents", "motif_perte", "responsable",
                  "notes"]
    sections = [
        ("L'affaire", [("intitule",), ("client", "contact"), ("etape", "probabilite"),
                       ("cloture_prevue", "responsable")]),
        ("Montants", [("montant_ht", "montant_mensuel")]),
        ("Contexte", [("concurrents",), ("motif_perte",), ("notes",)]),
    ]

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["contact"].queryset = Contact.objects.all()
        self.fields["etape"].initial = Etape.objects.filter(nature=Etape.Nature.EN_COURS).first()
        ref = self.instance.proposition_de_reference if self.instance.pk else None
        if ref:
            for nom in ("montant_ht", "montant_mensuel"):
                self.fields[nom].disabled = True
            self.fields["montant_ht"].help_text = (
                f"Repris du devis {ref.numero} (v{ref.version}). Pour les changer, modifier "
                "le devis ou en créer une nouvelle version.")

    def clean(self):
        donnees = super().clean()
        etape = donnees.get("etape")
        if etape and etape.nature == Etape.Nature.PERDUE and not donnees.get("motif_perte"):
            self.add_error("motif_perte", "Indiquer pourquoi l'affaire est perdue.")
        return donnees


class PropositionForm(Disposition, forms.ModelForm):
    class Meta:
        model = Proposition
        fields = ["objet", "validite", "conditions"]
    rangs = [("objet", "validite"), ("conditions",)]


class LigneForm(Disposition, forms.ModelForm):
    class Meta:
        model = LigneProposition
        fields = ["prestation", "libelle", "quantite", "prix_unitaire", "remise", "recurrent"]

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["libelle"].required = False
        self.fields["prix_unitaire"].required = False
        self.fields["prestation"].queryset = self.fields["prestation"].queryset.filter(actif=True)
        self.fields["prestation"].empty_label = "Saisie libre"
        self.fields["prestation"].label_from_instance = lambda p: p.libelle

    def clean(self):
        d = super().clean()
        p = d.get("prestation")
        if p:
            d["libelle"] = d.get("libelle") or p.libelle
            if d.get("prix_unitaire") in (None, ""):
                d["prix_unitaire"] = p.prix_unitaire
            d["recurrent"] = d.get("recurrent") or p.recurrent
        if not d.get("libelle"):
            self.add_error("libelle", "Choisir une prestation ou saisir un libellé.")
        if d.get("prix_unitaire") in (None, ""):
            self.add_error("prix_unitaire", "Indiquer un prix.")
        return d


LignesFormSet = forms.inlineformset_factory(
    Proposition, LigneProposition, form=LigneForm, extra=1, can_delete=True)


class ActiviteForm(Disposition, forms.ModelForm):
    class Meta:
        model = Activite
        fields = ["type", "objet", "echeance", "client", "opportunite", "resultat", "fait"]
        widgets = {"resultat": forms.Textarea(attrs={"rows": 3})}
    rangs = [("type", "echeance"), ("objet",), ("client", "opportunite"), ("resultat",), ("fait",)]

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["opportunite"].queryset = Opportunite.objects.select_related("client")


class ActiviteRapideForm(Disposition, forms.ModelForm):
    """Ajout d'une relance depuis une fiche (client, affaire, piste)."""
    class Meta:
        model = Activite
        fields = ["type", "objet", "echeance"]
        widgets = {"objet": forms.TextInput(attrs={"placeholder": "Rappeler pour…"})}


class CalculDeplacementForm(Disposition, forms.Form):
    distance = forms.DecimalField(label="Distance aller-retour (km)", min_value=0,
                                  max_digits=6, decimal_places=1)
    peage = forms.DecimalField(label="Péage aller-retour (€)", min_value=0, required=False,
                               max_digits=6, decimal_places=2)
    montagne = forms.BooleanField(label="Commune en montagne (majoration)", required=False)
    particulier = forms.BooleanField(label="Client particulier (prix TTC)", required=False)
    rangs = [("distance", "peage"), ("montagne",), ("particulier",)]
