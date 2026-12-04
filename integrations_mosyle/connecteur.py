"""Connecteur Mosyle (MDM Apple) de la marketplace des intégrations."""
from integrations.base import Champ, Connecteur, Secret, Synchro
from integrations.registre import enregistrer

from .api import URL_PAR_DEFAUT
from django.utils.translation import gettext_lazy as _


@enregistrer
class Mosyle(Connecteur):
    code = "mosyle"
    nom = "Mosyle"
    editeur = "Mosyle"
    categorie = _("Appareils Apple")
    description = (_("Les Mac, iPhone et iPad gérés de chaque client sur sa fiche : modèle, système, "
                   "utilisateur, dernier contact."))
    icone = "ordinateur"
    site = "https://mosyle.com"
    aide = (_("Dans Mosyle Business : Organisation › API Integration, activer l'API et créer un jeton d'accès. "
            "L'API exige aussi l'e-mail et le mot de passe d'un administrateur Mosyle (sans double "
            "authentification) : créez un administrateur dédié « Zapram PSA » en lecture seule. "
            "Sur la fiche d'un client, « Relier à Mosyle » choisit entre ce compte de votre société (appareils "
            "étiquetés du code client) et un compte Mosyle propre au client (identifiants dans son coffre 1Password)."))
    module = "support"
    champs = (
        Champ("url_api", _("Adresse de l'API"), type="url", defaut=URL_PAR_DEFAUT,
              aide=_("Mosyle Business. Pour Mosyle Manager (écoles) : https://managerapi.mosyle.com/v2.")),
        Champ("email", _("E-mail de l'administrateur Mosyle"), type="email",
              aide=_("Compte de votre société. Laisser vide si chaque client a son propre compte Mosyle.")),
    )
    secrets = (
        Secret("jeton", _("Jeton d'accès (accessToken)"), obligatoire=False,
               aide=_("Organisation › API Integration de la console Mosyle.")),
        Secret("mot_de_passe", _("Mot de passe de l'administrateur Mosyle"), obligatoire=False),
    )
    synchros = (
        Synchro("appareils", _("Appareils des clients"), sens="entrant", intervalle=360,
                description=_("Remplace la liste des appareils de chaque client relié, toutes les 6 heures.")),
    )
    urls = "integrations_mosyle.urls"
    panneau_client = "integrations_mosyle/panneau.html"

    # Fixé par l'écran d'un client pour ne synchroniser que lui (voir views.py).
    limiter_a = None

    def identifiants_zapram(self):
        from .api import Identifiants
        return Identifiants(jeton_acces=self.secret("jeton"), email=self.reglage("email") or "",
                            mot_de_passe=self.secret("mot_de_passe"), url=self.reglage("url_api") or URL_PAR_DEFAUT)

    def tester_connexion(self):
        from .synchro import tester_connexion
        return tester_connexion(self)

    def synchroniser(self, action, journal):
        from .synchro import synchroniser
        synchroniser(self, journal, client=self.limiter_a)

    def contexte_client(self, client, request):
        from .forms import LienMosyleForm
        from .models import LienMosyle
        lien = LienMosyle.objects.filter(client=client).first()
        appareils = list(client.appareils_mosyle.all())
        return {
            "lien": lien, "appareils": appareils,
            "silencieux": sum(1 for a in appareils if a.silencieux),
            "form": LienMosyleForm(instance=lien or LienMosyle(client=client)),
            "compte_zapram": self.identifiants_zapram().complets(),
        }
