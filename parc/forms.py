from django import forms

from clients.models import Contact
from espace.forms import Disposition

from .models import Appareil, Perimetre, ServiceCouvert
from django.utils.translation import gettext as _, gettext_lazy


class AppareilForm(Disposition, forms.ModelForm):
    rangs = [("type", "nom"), ("modele", "numero_serie"), ("systeme", "contact"), ("notes",)]

    class Meta:
        model = Appareil
        fields = ["type", "nom", "modele", "numero_serie", "systeme", "contact", "notes"]
        help_texts = {"contact": gettext_lazy("Utilisateur principal de l'appareil, parmi les contacts du client.")}

    def __init__(self, *args, client=None, **kwargs):
        super().__init__(*args, **kwargs)
        self.client = client or self.instance.client
        self.fields["contact"].queryset = Contact.objects.filter(clients=self.client).order_by("nom", "prenom")
        self.fields["contact"].required = False
        if self.instance.pk and not self.instance.saisi_a_la_main:
            # Remonté par un outil : la description vient de l'outil et serait écrasée à la synchronisation.
            for champ in ("nom", "modele", "numero_serie", "systeme"):
                self.fields[champ].disabled = True
                self.fields[champ].help_text = _("Remonté par l'outil de gestion : modifiez-le là-bas.")

    def clean_numero_serie(self):
        serie = (self.cleaned_data.get("numero_serie") or "").strip().upper()
        if serie and Appareil.objects.filter(client=self.client, numero_serie=serie).exclude(pk=self.instance.pk).exists():
            raise forms.ValidationError(_("Ce client a déjà un appareil avec ce numéro de série."))
        return serie

    def save(self, commit=True):
        a = super().save(commit=False)
        a.client = self.client
        if "contact" in self.changed_data:
            a.contact_choisi = True
        if not a.pk:
            a.saisi_a_la_main = True
        if commit:
            a.save()
        return a


class PerimetreForm(forms.ModelForm):
    class Meta:
        model = Perimetre
        fields = ["auto_appareils", "auto_utilisateurs"]


class ServiceForm(Disposition, forms.ModelForm):
    quantite = forms.IntegerField(label=gettext_lazy("quantité"), min_value=1, initial=1)

    class Meta:
        model = ServiceCouvert
        fields = ["libelle", "quantite", "notes"]
        widgets = {"libelle": forms.TextInput(attrs={"placeholder": gettext_lazy("Microsoft 365 Business Premium"),
                                                     "list": "services-connus"})}
