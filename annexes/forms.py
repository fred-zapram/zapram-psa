from django import forms

from espace.forms import Disposition

from .models import PieceJointeDevis, PropositionCommerciale


class FichiersMultiples(forms.ClearableFileInput):
    allow_multiple_selected = True


class ChampFichiers(forms.FileField):
    widget = FichiersMultiples

    def clean(self, data, initial=None):
        if isinstance(data, (list, tuple)):
            return [super(ChampFichiers, self).clean(d, initial) for d in data if d]
        return [super().clean(data, initial)] if data else []


class AjoutForm(forms.Form):
    origine = forms.ChoiceField(choices=[(PieceJointeDevis.Origine.FICHIER, "Document"),
                                         (PieceJointeDevis.Origine.UNIFI, "UniFi Design Center")],
                                initial=PieceJointeDevis.Origine.FICHIER)
    fichiers = ChampFichiers(required=False)
    lien = forms.URLField(required=False, max_length=500, assume_scheme="https")

    def clean(self):
        donnees = super().clean()
        if not donnees.get("fichiers") and not donnees.get("lien"):
            raise forms.ValidationError("Choisissez un fichier ou collez un lien.")
        return donnees


class PropositionCommercialeForm(Disposition, forms.ModelForm):
    class Meta:
        model = PropositionCommerciale
        fields = ["titre", "tlp", "contexte", "si_existant", "besoins", "solution", "mise_en_oeuvre",
                  "support", "inclure_couts", "joindre_signature"]
        widgets = {c: forms.Textarea(attrs={"rows": 7, "data-markdown": ""})
                   for c in ["contexte", "si_existant", "besoins", "solution", "mise_en_oeuvre", "support"]}
    sections = [
        ("Page de garde", [("titre", "tlp")]),
        ("Situation", ["contexte"]),
        ("État des lieux", ["si_existant", "besoins"]),
        ("Proposition", ["solution", "mise_en_oeuvre", "inclure_couts"]),
        ("Contrat de support", ["support"]),
        ("Envoi", ["joindre_signature"]),
    ]
