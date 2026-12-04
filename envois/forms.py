from django import forms
from django.core.validators import validate_email

from espace.forms import Disposition

from .services import adresses
from django.utils.translation import gettext as _, gettext_lazy


def _verifier(texte, obligatoire):
    liste = adresses(texte)
    if obligatoire and not liste:
        raise forms.ValidationError(_("Indiquer au moins une adresse."))
    for a in liste:
        try:
            validate_email(a)
        except forms.ValidationError:
            raise forms.ValidationError((_("Adresse illisible : %(a)s") % {"a": a}))
    return ", ".join(liste)


class EnvoiForm(Disposition, forms.Form):
    a = forms.CharField(label=gettext_lazy("à"), help_text=gettext_lazy("Plusieurs adresses : les séparer par des virgules."))
    copie = forms.CharField(label=gettext_lazy("copie"), required=False)
    objet = forms.CharField(max_length=200)
    message = forms.CharField(widget=forms.Textarea(attrs={"rows": 12}))

    rangs = [("a", "copie"), "objet", "message"]

    def clean_a(self):
        return _verifier(self.cleaned_data["a"], True)

    def clean_copie(self):
        return _verifier(self.cleaned_data["copie"], False)


class EnvoiDevisForm(EnvoiForm):
    annexes = forms.BooleanField(label=gettext_lazy("joindre les annexes PDF (proposition commerciale, pièces du devis)"),
                                 required=False, initial=True)

    rangs = [("a", "copie"), "objet", "message", "annexes"]
