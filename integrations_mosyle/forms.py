from django import forms

from .models import LienMosyle


class LienMosyleForm(forms.ModelForm):
    class Meta:
        model = LienMosyle
        fields = ["mode", "etiquette", "element_1password"]
        widgets = {"mode": forms.RadioSelect}
