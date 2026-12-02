from django import forms

from espace.forms import Disposition

from .models import Documentation


class ReglagesForm(Disposition, forms.ModelForm):
    class Meta:
        model = Documentation
        fields = ["tlp", "coffre_1password", "image_disque"]
    rangs = ["tlp", ("coffre_1password", "image_disque")]


class GenerationForm(forms.Form):
    finale = forms.BooleanField(label="Version finale (sans filigrane)", required=False)
    garder_vides = forms.BooleanField(label="Garder les sections vides", required=False, initial=True)
