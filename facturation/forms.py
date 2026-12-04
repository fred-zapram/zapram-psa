from django import forms

from espace.forms import Disposition

from .models import Echeancier, Facture, LigneFacture
from django.utils.translation import gettext as _, gettext_lazy


class EcheancierForm(Disposition, forms.ModelForm):
    class Meta:
        model = Echeancier
        fields = ["acompte_pourcentage", "taux_tva", "delai_paiement", "mensuel_debut", "mensuel_fin", "terme",
                  "finaliser_mensualites", "actif"]
    sections = [
        (gettext_lazy("Ponctuel"), [("acompte_pourcentage", "taux_tva", "delai_paiement")]),
        (gettext_lazy("Mensualités"), [("mensuel_debut", "mensuel_fin"), ("terme",), ("finaliser_mensualites",), ("actif",)]),
    ]

    def clean(self):
        donnees = super().clean()
        pct = donnees.get("acompte_pourcentage")
        if pct is not None and not (0 <= pct <= 100):
            self.add_error("acompte_pourcentage", _("De 0 à 100 %."))
        debut, fin = donnees.get("mensuel_debut"), donnees.get("mensuel_fin")
        if debut and fin and fin < debut:
            self.add_error("mensuel_fin", _("La fin vient avant le début."))
        delai = donnees.get("delai_paiement")
        if delai is not None and delai > 60:
            self.add_error("delai_paiement", _("60 jours au plus entre professionnels (article L441-10 du Code de commerce)."))
        return donnees


class FactureForm(Disposition, forms.ModelForm):
    class Meta:
        model = Facture
        fields = ["date", "objet", "mentions"]
        widgets = {"mentions": forms.Textarea(attrs={"rows": 3})}
    rangs = [("date", "objet"), ("mentions",)]


class LigneFactureForm(Disposition, forms.ModelForm):
    class Meta:
        model = LigneFacture
        fields = ["libelle", "quantite", "prix_unitaire", "unite", "taux_tva"]


LignesFactureFormSet = forms.inlineformset_factory(
    Facture, LigneFacture, form=LigneFactureForm, extra=1, can_delete=True)
