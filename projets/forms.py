from django import forms
from django.contrib.auth import get_user_model

from espace.forms import Disposition

from .models import ModeleProjet, ModeleTache, Projet, SaisieTempsTache, Tache
from django.utils.translation import gettext as _, gettext_lazy


def equipe():
    return get_user_model().objects.filter(is_active=True, is_staff=True).order_by("first_name", "username")


class ProjetForm(Disposition, forms.ModelForm):
    modeles = forms.ModelMultipleChoiceField(
        ModeleProjet.objects.filter(actif=True), required=False, widget=forms.CheckboxSelectMultiple,
        label=gettext_lazy("Modèles de tâches à appliquer"))
    importer_lignes = forms.BooleanField(
        required=False, initial=True, label=gettext_lazy("Une tâche par ligne de service ou d'intervention du bon de commande"))

    class Meta:
        model = Projet
        fields = ["nom", "client", "bon_commande", "responsable", "date_debut", "date_fin_prevue", "description"]
        widgets = {"description": forms.Textarea(attrs={"rows": 3})}

    rangs = ["nom", ("client", "bon_commande"), ("responsable", "date_debut", "date_fin_prevue"), "description"]

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        from commandes.models import BonCommande
        self.fields["responsable"].queryset = equipe()
        bcs = BonCommande.objects.exclude(statut=BonCommande.Statut.ANNULE).select_related("client")
        client_id = self.initial.get("client") or (self.instance.client_id if self.instance.pk else None)
        if client_id:
            bcs = bcs.filter(client_id=getattr(client_id, "pk", client_id))
        self.fields["bon_commande"].queryset = bcs
        self.fields["bon_commande"].label_from_instance = lambda bc: f"{bc.numero} · {bc.objet or bc.client}"
        if self.instance.pk:
            del self.fields["modeles"], self.fields["importer_lignes"]

    def clean(self):
        donnees = super().clean()
        bc, client = donnees.get("bon_commande"), donnees.get("client")
        if bc and client and bc.client_id != client.pk:
            self.add_error("bon_commande", _("Ce bon de commande est celui d'un autre client."))
        debut, fin = donnees.get("date_debut"), donnees.get("date_fin_prevue")
        if debut and fin and fin < debut:
            self.add_error("date_fin_prevue", _("La fin prévue précède le début."))
        return donnees


class TacheRapideForm(forms.ModelForm):
    """Ajout d'une tâche en une ligne, depuis la fiche du projet."""
    class Meta:
        model = Tache
        fields = ["titre", "etape", "assigne", "echeance"]

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["assigne"].queryset = equipe()
        self.fields["assigne"].empty_label = _("Personne")
        self.fields["echeance"].widget.input_type = "date"
        for nom, champ in self.fields.items():
            champ.widget.attrs["class"] = "champ"
            champ.widget.attrs["aria-label"] = champ.label
        self.fields["titre"].widget.attrs["placeholder"] = _("Nouvelle tâche…")
        self.fields["etape"].widget.attrs["placeholder"] = _("Étape")
        self.fields["etape"].widget.attrs["list"] = "etapes"


class TacheForm(Disposition, forms.ModelForm):
    class Meta:
        model = Tache
        fields = ["titre", "etape", "statut", "priorite", "assigne", "echeance", "estimation_min", "description"]
        widgets = {"description": forms.Textarea(attrs={"rows": 5})}

    rangs = ["titre", ("etape", "statut", "priorite"), ("assigne", "echeance", "estimation_min"), "description"]

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["assigne"].queryset = equipe()
        self.fields["etape"].widget.attrs["list"] = "etapes"


class SaisieTempsForm(forms.ModelForm):
    duree = forms.CharField(label=gettext_lazy("Durée"), max_length=12,
                            help_text=gettext_lazy("En minutes (45) ou en heures (1h30, 1,5 h)."))

    class Meta:
        model = SaisieTempsTache
        fields = ["date", "description"]

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["date"].widget.input_type = "date"
        self.fields["date"].widget.format = "%Y-%m-%d"
        for nom, champ in self.fields.items():
            champ.widget.attrs["class"] = "champ"
            champ.widget.attrs["aria-label"] = champ.label
        self.fields["duree"].widget.attrs["placeholder"] = "1h30"
        self.fields["description"].widget.attrs["placeholder"] = _("Ce qui a été fait")

    def clean_duree(self):
        minutes = lire_duree(self.cleaned_data["duree"])
        if not minutes:
            raise forms.ValidationError(_("Durée illisible : écrire 45, 45 min, 1h30 ou 1,5 h."))
        if minutes > 24 * 60:
            raise forms.ValidationError(_("Plus de 24 heures sur une seule saisie : la découper par jour."))
        return minutes

    def save(self, commit=True):
        self.instance.duree_min = self.cleaned_data["duree"]
        return super().save(commit)


def lire_duree(texte):
    """« 45 », « 45 min », « 1h30 », « 1 h », « 1,5 h », « 2.25h » → minutes, ou None."""
    import re
    t = (texte or "").strip().lower().replace(" ", "").replace(",", ".")
    m = re.fullmatch(r"(\d+)h(\d{1,2})?(min)?", t)
    if m:
        return int(m.group(1)) * 60 + int(m.group(2) or 0)
    m = re.fullmatch(r"(\d+(?:\.\d+)?)h", t)
    if m:
        return round(float(m.group(1)) * 60)
    m = re.fullmatch(r"(\d+)(?:min|mn|m)?", t)
    if m:
        return int(m.group(1))
    return None


class ModeleProjetForm(Disposition, forms.ModelForm):
    class Meta:
        model = ModeleProjet
        fields = ["nom", "description", "actif"]
        widgets = {"description": forms.Textarea(attrs={"rows": 2})}

    rangs = ["nom", "description", "actif"]


class ModeleTacheForm(forms.ModelForm):
    class Meta:
        model = ModeleTache
        fields = ["titre", "etape", "estimation_min", "decalage_jours", "ordre"]

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        for nom, champ in self.fields.items():
            champ.widget.attrs["class"] = "champ" + (" champ--nombre" if nom != "titre" and nom != "etape" else "")
            champ.widget.attrs["aria-label"] = champ.label
        self.fields["etape"].widget.attrs["list"] = "etapes"


ModeleTachesFormSet = forms.inlineformset_factory(
    ModeleProjet, ModeleTache, form=ModeleTacheForm, extra=3, can_delete=True)
