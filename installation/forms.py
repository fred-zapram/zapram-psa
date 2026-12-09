"""Formulaires des étapes de l'assistant d'installation."""
import hashlib
import re

from django import forms

from config.theme import COULEURS_NEUTRES
from espace.forms import Disposition
from langues.catalogue import LANGUES
from langues.devises import choix as choix_devises, devise_principale
from langues.services import langue_installation

from .catalogue import OPTIONS
from .models import Installation, Logo
from .options import completer
from django.utils.translation import gettext as _, gettext_lazy

TAILLE_MAX_LOGO = 2 * 1024 * 1024
TYPES_LOGO = {"image/svg+xml": "svg", "image/png": "png", "image/jpeg": "jpg", "image/webp": "webp"}
SIGNATURES = ((b"\x89PNG\r\n\x1a\n", "image/png"), (b"\xff\xd8\xff", "image/jpeg"))
LIBELLES_COULEURS = {
    "principale": gettext_lazy("Couleur principale"), "nuit": gettext_lazy("Couleur sombre (menu)"), "ciel": gettext_lazy("Couleur claire"),
    "pale": gettext_lazy("Fond pâle"), "accent_sombre": gettext_lazy("Accent en mode sombre"), "accent_fond_sombre": gettext_lazy("Fond d'accent en mode sombre"),
}


def type_logo(contenu):
    """Type MIME reconnu au contenu (pas au nom du fichier), ou None."""
    for signature, mime in SIGNATURES:
        if contenu.startswith(signature):
            return mime
    if contenu[:4] == b"RIFF" and contenu[8:12] == b"WEBP":
        return "image/webp"
    debut = contenu[:2048].lstrip().lower()
    if debut.startswith((b"<?xml", b"<svg", b"<!--")) and b"<svg" in contenu[:4096].lower():
        return "image/svg+xml"
    return None


def svg_sur(contenu):
    """Refuse un SVG qui embarque du script ou des ressources externes."""
    texte = contenu.decode("utf-8", errors="replace").lower()
    if re.search(r"<script|<foreignobject|\son[a-z]+\s*=|javascript:|<!entity", texte):
        return False
    return not re.search(r"""(?:href|src)\s*=\s*["']\s*(?:https?:|//)""", texte)


class SocieteForm(Disposition, forms.ModelForm):
    rangs = [("langue",), ("societe_nom", "sigle"), ("devise",)]

    class Meta:
        model = Installation
        fields = ["langue", "societe_nom", "sigle", "devise"]

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["societe_nom"].required = True
        langue = self.fields["langue"]
        langue.required = False  # sans réponse : PSA_LANGUE, sinon le français
        langue.choices = [(x.code, f"{x.drapeau} {x.nom}") for x in LANGUES]
        langue.help_text = _("Langue de l'interface pour qui n'en a pas choisi (chacun peut choisir la "
                             "sienne en bas du menu), des documents et des mails aux clients. Les étapes du "
                             "pipeline, catégories du support, réponses types et modèles de départ encore "
                             "intacts passent dans cette langue.")
        if not self.instance.langue:
            self.initial["langue"] = langue_installation()
        devise = self.fields["devise"]
        devise.required = False  # sans réponse : PSA_DEVISE, sinon l'euro
        devise.choices = choix_devises()
        devise.help_text = _("Prix de vente, devis, factures et tableaux de bord, au format de la langue "
                             "(« 12 345,60 $ », « $12,345.60 »). Changer de devise ne convertit pas les "
                             "montants déjà saisis. Les achats en devises gardent leur taux par commande.")
        if not self.instance.devise:
            self.initial["devise"] = devise_principale()


class CharteForm(Disposition, forms.Form):
    def __init__(self, *args, installation, couleurs_theme, logos, apercus=None, **kwargs):
        super().__init__(*args, **kwargs)
        self.installation = installation
        self.logos = logos
        self.apercus = apercus or {}  # adresse des fichiers du thème, pour l'aperçu
        for cle, libelle in LIBELLES_COULEURS.items():
            self.fields[f"couleur_{cle}"] = forms.RegexField(
                label=libelle, regex=r"^#[0-9A-Fa-f]{6}$", required=False,
                initial=(installation.couleurs or {}).get(cle) or couleurs_theme[cle],
                error_messages={"invalid": _("Couleur au format #RRVVBB.")},
                widget=forms.TextInput(attrs={"type": "color"}))
        for cle, libelle in Logo.CLES:
            self.fields[f"logo_{cle}"] = forms.FileField(
                label=libelle, required=False,
                widget=forms.ClearableFileInput(attrs={"accept": ".svg,.png,.jpg,.jpeg,.webp"}))
            self.fields[f"retirer_{cle}"] = forms.BooleanField(label=_("Retirer"), required=False)

    def blocs(self):
        couleurs = [tuple(f"couleur_{c}" for c in list(LIBELLES_COULEURS)[i:i + 2])
                    for i in range(0, len(LIBELLES_COULEURS), 2)]
        return [("Couleurs", self._rangs(couleurs))]

    def champs_logos(self):
        return [{"cle": cle, "libelle": libelle, "champ": self[f"logo_{cle}"], "retirer": self[f"retirer_{cle}"],
                 "actuel": self.logos.get(cle), "theme": self.apercus.get(cle)} for cle, libelle in Logo.CLES]

    def clean(self):
        donnees = super().clean()
        for cle, _x in Logo.CLES:
            fichier = donnees.get(f"logo_{cle}")
            if not fichier:
                continue
            if fichier.size > TAILLE_MAX_LOGO:
                self.add_error(f"logo_{cle}", _("Fichier trop lourd (2 Mo au plus)."))
                continue
            contenu = fichier.read()
            mime = type_logo(contenu)
            if mime is None:
                self.add_error(f"logo_{cle}", _("Format non reconnu : SVG, PNG, JPEG ou WebP."))
            elif mime == "image/svg+xml" and not svg_sur(contenu):
                self.add_error(f"logo_{cle}", _("Ce SVG contient du script ou des liens externes : "
                                              "exportez-le sans (Inkscape : « SVG simple »)."))
            else:
                donnees[f"_logo_{cle}"] = (fichier.name, mime, contenu)
        return donnees

    def enregistrer(self):
        d = self.cleaned_data
        couleurs = {cle: d[f"couleur_{cle}"].upper() for cle in COULEURS_NEUTRES if d.get(f"couleur_{cle}")}
        self.installation.couleurs = couleurs
        for cle, _x in Logo.CLES:
            if f"_logo_{cle}" in d:
                nom, mime, contenu = d[f"_logo_{cle}"]
                Logo.objects.update_or_create(cle=cle, defaults={
                    "nom_fichier": nom[:200], "type_mime": mime, "contenu": contenu,
                    "empreinte": hashlib.sha256(contenu).hexdigest()[:16]})
            elif d.get(f"retirer_{cle}"):
                Logo.objects.filter(cle=cle).delete()


class TechnosForm(forms.Form):
    """Une question = un groupe de boutons radio (étapes Identité, Proxy, Agenda, Fichiers)."""

    def __init__(self, *args, questions, installation, **kwargs):
        super().__init__(*args, **kwargs)
        self.questions = questions
        for q in questions:
            initial = (installation.technos or {}).get(q.code) or q.detecte()
            self.fields[q.code] = forms.ChoiceField(
                label=q.titre, choices=[(c.code, c.nom) for c in q.choix], initial=initial or None,
                widget=forms.RadioSelect, required=True,
                error_messages={"required": _("Choisissez une réponse, ou passez l'étape.")})

    def groupes(self):
        """Pour le gabarit : question, champ et choix (avec la case cochée)."""
        resultat = []
        for q in self.questions:
            champ = self[q.code]
            valeur = str(champ.value() or "")
            detecte = q.par_code(q.detecte())
            resultat.append({"q": q, "champ": champ, "detecte": detecte.nom if detecte else "",
                             "choix": [{"c": c, "coche": c.code == valeur, "id": f"id_{q.code}_{c.code}"}
                                       for c in q.choix]})
        return resultat


class OptionsForm(forms.Form):
    def __init__(self, *args, installation, imposees, **kwargs):
        super().__init__(*args, **kwargs)
        self.imposees = imposees
        self.fields["options"] = forms.MultipleChoiceField(
            choices=[(o.code, o.nom) for o in OPTIONS], required=False, widget=forms.CheckboxSelectMultiple,
            initial=list(installation.options or []))

    def lignes(self):
        coches = set(self["options"].value() or [])
        return [{"o": o, "coche": o.code in coches or o.code in self.imposees, "imposee": o.code in self.imposees}
                for o in OPTIONS]

    def codes(self):
        return sorted(completer(self.cleaned_data["options"]))
