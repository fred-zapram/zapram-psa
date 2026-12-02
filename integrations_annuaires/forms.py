from django import forms

from .models import SourceAnnuaire


class SourceAnnuaireForm(forms.ModelForm):
    class Meta:
        model = SourceAnnuaire
        fields = ["type", "locataire", "admin_google", "groupe", "creer_contacts", "couper_portail", "active"]
        widgets = {"type": forms.RadioSelect}

    def clean(self):
        donnees = super().clean()
        type_ = donnees.get("type")
        if type_ == SourceAnnuaire.Type.ENTRA and not (donnees.get("locataire") or "").strip():
            self.add_error("locataire", "Indiquez l'ID du locataire ou le domaine Microsoft 365 du client.")
        if type_ == SourceAnnuaire.Type.GOOGLE and not donnees.get("admin_google"):
            self.add_error("admin_google", "Indiquez un administrateur Google Workspace du client.")
        return donnees
