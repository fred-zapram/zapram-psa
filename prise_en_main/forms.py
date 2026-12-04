from django import forms

from clients.models import Client, Contact
from espace.forms import Disposition

from .models import Poste, normaliser_id
from django.utils.translation import gettext as _


class PosteForm(Disposition, forms.ModelForm):
    class Meta:
        model = Poste
        fields = ["outil", "identifiant", "nom", "client", "contact", "note", "a_verifier"]
        widgets = {"identifiant": forms.TextInput(attrs={"autocomplete": "off", "placeholder": "123 456 789",
                                                         "spellcheck": "false"})}

    rangs = [("outil", "identifiant"), ("nom",), ("client", "contact"), ("note",), ("a_verifier",)]

    def __init__(self, *args, client=None, **kwargs):
        super().__init__(*args, **kwargs)
        from .outils import actifs
        outils = actifs()
        codes = [c.code for c in outils] or [self.instance.outil]
        if self.instance.pk and self.instance.outil not in codes:
            codes.append(self.instance.outil)
        self.fields["outil"].choices = [(v, l) for v, l in self.fields["outil"].choices if v in codes]
        if len(self.fields["outil"].choices) == 1:
            self.fields["outil"].initial = self.fields["outil"].choices[0][0]
        self.fields["client"].queryset = Client.objects.order_by("nom")
        self.fields["client"].required = True
        contacts = Contact.objects.order_by("nom", "prenom")
        cible = client or self.instance.client
        if client is not None:
            self.fields["client"].initial = client
            self.fields["client"].widget = forms.HiddenInput()
            self.rangs = [("outil", "identifiant"), ("nom",), ("contact",), ("note",)]
        if cible is not None:
            contacts = contacts.filter(clients=cible)
        self.fields["contact"].queryset = contacts
        self.fields["contact"].empty_label = _("Personne en particulier")
        if not self.instance.pk:
            del self.fields["a_verifier"]
            self.rangs = [r for r in self.rangs if r != ("a_verifier",)]

    def clean(self):
        d = super().clean()
        outil, valeur = d.get("outil"), d.get("identifiant")
        if outil and valeur:
            try:
                d["identifiant"] = normaliser_id(valeur, outil)
            except forms.ValidationError as e:
                self.add_error("identifiant", e)
            else:
                autre = (Poste.objects.filter(outil=outil, identifiant=d["identifiant"])
                         .exclude(pk=self.instance.pk).first())
                if autre:
                    self.add_error("identifiant", (_("Cet ID est déjà enregistré : %(autre)s (%(valeur)s).") % {"autre": autre, "valeur": autre.client or _('sans client')}))
        if d.get("contact") and d.get("client") and not d["contact"].clients.filter(pk=d["client"].pk).exists():
            self.add_error("contact", _("Ce contact n'est pas rattaché à ce client."))
        return d
