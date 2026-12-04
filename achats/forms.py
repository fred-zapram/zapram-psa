from django import forms
from django.contrib.auth.models import User

from catalogue.models import Article
from espace.forms import Disposition
from langues.devises import devise_principale

from .models import (ArticleFournisseur, BonLivraison, CommandeFournisseur, Entrepot, Fournisseur,
                     LigneCommandeFournisseur, LigneLivraison, ReglageStock)


class FournisseurForm(Disposition, forms.ModelForm):
    class Meta:
        model = Fournisseur
        fields = ["nom", "siren", "tva_intracom", "email", "telephone", "site_web", "adresse", "devise",
                  "numero_client", "delai_jours", "notes", "actif"]
        widgets = {"adresse": forms.Textarea(attrs={"rows": 3}), "notes": forms.Textarea(attrs={"rows": 3}),
                   "siren": forms.TextInput(attrs={"inputmode": "numeric", "placeholder": "123456789"})}

    sections = [
        ("Identité", ["nom", ("siren", "tva_intracom")]),
        ("Pour commander", [("email", "telephone"), ("site_web", "numero_client"), ("devise", "delai_jours"),
                            "adresse"]),
        ("Notes", ["notes", "actif"]),
    ]


class TarifForm(Disposition, forms.ModelForm):
    class Meta:
        model = ArticleFournisseur
        fields = ["article", "reference", "prix_achat", "devise", "principal"]

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["article"].queryset = Article.objects.filter(actif=True)
        self.fields["prix_achat"].widget.attrs["class"] = "champ champ--nombre"


TarifsFormSet = forms.inlineformset_factory(Fournisseur, ArticleFournisseur, form=TarifForm, extra=1,
                                            can_delete=True)


class CommandeFournisseurForm(Disposition, forms.ModelForm):
    class Meta:
        model = CommandeFournisseur
        fields = ["fournisseur", "reference_fournisseur", "devise", "taux_change", "entrepot",
                  "commandee_le", "livraison_prevue", "frais_port", "responsable", "notes"]
        widgets = {"notes": forms.Textarea(attrs={"rows": 3})}

    rangs = [("fournisseur", "reference_fournisseur"), ("devise", "taux_change", "frais_port"),
             ("entrepot", "commandee_le", "livraison_prevue"), "responsable", "notes"]

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["fournisseur"].queryset = Fournisseur.objects.filter(actif=True)
        self.fields["entrepot"].queryset = Entrepot.objects.filter(actif=True)
        self.fields["responsable"].queryset = User.objects.filter(is_active=True, is_staff=True)

    def clean(self):
        d = super().clean()
        if d.get("devise") == devise_principale():
            d["taux_change"] = 1
        elif d.get("taux_change") is not None and d["taux_change"] <= 0:
            self.add_error("taux_change", "Taux positif attendu.")
        return d


class LigneCFForm(Disposition, forms.ModelForm):
    class Meta:
        model = LigneCommandeFournisseur
        fields = ["article", "libelle", "reference", "quantite", "prix_unitaire"]

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["article"].queryset = Article.objects.filter(actif=True)
        self.fields["libelle"].required = False
        for nom in ("quantite", "prix_unitaire"):
            self.fields[nom].widget.attrs["class"] = "champ champ--nombre"

    def clean(self):
        d = super().clean()
        if not d.get("libelle") and d.get("article"):
            d["libelle"] = d["article"].libelle[:200]
        if not d.get("libelle") and not d.get("DELETE") and self.has_changed():
            self.add_error("libelle", "Libellé ou article attendu.")
        if d.get("quantite") is not None and d["quantite"] <= 0:
            self.add_error("quantite", "Quantité positive attendue.")
        return d


LignesCFFormSet = forms.inlineformset_factory(CommandeFournisseur, LigneCommandeFournisseur, form=LigneCFForm,
                                              extra=2, can_delete=True)


class EntrepotForm(Disposition, forms.ModelForm):
    class Meta:
        model = Entrepot
        fields = ["nom", "adresse", "defaut", "actif"]
        widgets = {"adresse": forms.Textarea(attrs={"rows": 3})}


class ReglageStockForm(Disposition, forms.ModelForm):
    class Meta:
        model = ReglageStock
        fields = ["suivi_serie", "stock_minimum", "emplacement"]

    rangs = [("stock_minimum", "emplacement"), "suivi_serie"]


class AjustementForm(Disposition, forms.Form):
    entrepot = forms.ModelChoiceField(Entrepot.objects.filter(actif=True), label="entrepôt")
    quantite = forms.DecimalField(label="quantité comptée", min_value=0, max_digits=10, decimal_places=2)
    cout_unitaire = forms.DecimalField(label="coût unitaire", required=False, min_value=0, max_digits=12,
                                       decimal_places=4, help_text="Dans la devise principale, pour valoriser une entrée hors commande.")
    motif = forms.CharField(max_length=200, required=False)

    rangs = [("entrepot", "quantite", "cout_unitaire"), "motif"]


class TransfertForm(Disposition, forms.Form):
    origine = forms.ModelChoiceField(Entrepot.objects.filter(actif=True), label="depuis")
    destination = forms.ModelChoiceField(Entrepot.objects.filter(actif=True), label="vers")
    quantite = forms.DecimalField(label="quantité", min_value=0, max_digits=10, decimal_places=2)
    series = forms.CharField(label="n° de série", required=False, widget=forms.Textarea(attrs={"rows": 2}),
                             help_text="Un par ligne, pour les articles suivis par série.")

    rangs = [("origine", "destination", "quantite"), "series"]


class BonLivraisonForm(Disposition, forms.ModelForm):
    class Meta:
        model = BonLivraison
        fields = ["client", "site", "entrepot", "livre_le", "notes"]
        widgets = {"notes": forms.Textarea(attrs={"rows": 3})}

    rangs = [("client", "site"), ("entrepot", "livre_le"), "notes"]

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["entrepot"].queryset = Entrepot.objects.filter(actif=True)
        client = self.instance.client if self.instance.client_id else None
        if client is not None:
            self.fields["site"].queryset = client.sites.all()
            self.fields["client"].disabled = True

    def clean(self):
        d = super().clean()
        if d.get("site") and d.get("client") and d["site"].client_id != d["client"].pk:
            self.add_error("site", "Ce site n'est pas celui du client.")
        return d


class LigneLivraisonForm(Disposition, forms.ModelForm):
    class Meta:
        model = LigneLivraison
        fields = ["article", "libelle", "quantite", "numeros_serie"]
        widgets = {"numeros_serie": forms.Textarea(attrs={"rows": 1, "placeholder": "Un n° par ligne"})}

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["article"].queryset = Article.objects.filter(actif=True)
        self.fields["libelle"].required = False
        self.fields["quantite"].widget.attrs["class"] = "champ champ--nombre"

    def clean(self):
        d = super().clean()
        if not d.get("libelle") and d.get("article"):
            d["libelle"] = d["article"].libelle[:200]
        if not d.get("libelle") and not d.get("DELETE") and self.has_changed():
            self.add_error("libelle", "Désignation ou article attendu.")
        return d


LignesBLFormSet = forms.inlineformset_factory(BonLivraison, LigneLivraison, form=LigneLivraisonForm, extra=1,
                                              can_delete=True)
