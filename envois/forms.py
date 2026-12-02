from django import forms
from django.core.validators import validate_email

from espace.forms import Disposition

from .services import adresses


def _verifier(texte, obligatoire):
    liste = adresses(texte)
    if obligatoire and not liste:
        raise forms.ValidationError("Indiquer au moins une adresse.")
    for a in liste:
        try:
            validate_email(a)
        except forms.ValidationError:
            raise forms.ValidationError(f"Adresse illisible : {a}")
    return ", ".join(liste)


class EnvoiForm(Disposition, forms.Form):
    a = forms.CharField(label="à", help_text="Plusieurs adresses : les séparer par des virgules.")
    copie = forms.CharField(label="copie", required=False)
    objet = forms.CharField(max_length=200)
    message = forms.CharField(widget=forms.Textarea(attrs={"rows": 12}))

    rangs = [("a", "copie"), "objet", "message"]

    def clean_a(self):
        return _verifier(self.cleaned_data["a"], True)

    def clean_copie(self):
        return _verifier(self.cleaned_data["copie"], False)


class EnvoiDevisForm(EnvoiForm):
    annexes = forms.BooleanField(label="joindre les annexes PDF (proposition commerciale, pièces du devis)",
                                 required=False, initial=True)

    rangs = [("a", "copie"), "objet", "message", "annexes"]
