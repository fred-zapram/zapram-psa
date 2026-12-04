from django import forms

from espace.forms import Disposition

from .models import Documentation
from django.utils.translation import gettext_lazy as _


class ReglagesForm(Disposition, forms.ModelForm):
    class Meta:
        model = Documentation
        fields = ["tlp", "coffre_1password", "image_disque"]
    rangs = ["tlp", ("coffre_1password", "image_disque")]


class GenerationForm(forms.Form):
    finale = forms.BooleanField(label=_("Version finale (sans filigrane)"), required=False)
    garder_vides = forms.BooleanField(label=_("Garder les sections vides"), required=False, initial=True)
