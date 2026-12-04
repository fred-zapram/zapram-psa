"""Connecteur Jamf Pro : Mac, iPhone et iPad gérés des clients sur leur fiche, un site Jamf par client."""
from integrations.base import Champ, Connecteur, ErreurConnecteur, Secret, Synchro
from integrations.registre import enregistrer

from .models import CODE, sites
from django.utils.translation import gettext_lazy as _
from django.utils.translation import gettext_lazy


@enregistrer
class JamfPro(Connecteur):
    code = CODE
    nom = gettext_lazy("Jamf Pro")
    editeur = "Jamf"
    categorie = gettext_lazy("Gestion des appareils (MDM)")
    description = (_("Mac, iPhone et iPad gérés par Jamf Pro, un site Jamf par client, sur sa fiche : modèle, "
                   "système, utilisateur, dernier inventaire."))
    icone = "ordinateur"
    site = "https://www.jamf.com/products/jamf-pro/"
    aide = (gettext_lazy("Dans Jamf Pro : Réglages › Système › Rôles et clients API. Créez un rôle en lecture seule "
            "(Read Computers, Read Mobile Devices, Read Sites), puis un client API avec ce rôle et générez son "
            "secret : il va dans le coffre puis dans les secrets du serveur, jamais ici. Un site Jamf par client : mettez son "
            "code client (CUAAMM-XXXX) dans le nom du site, ou rattachez-le dans l'écran « Sites »."))
    module = "support"
    champs = (
        Champ("url", gettext_lazy("Adresse de Jamf Pro"), type="url", obligatoire=True,
              aide=gettext_lazy("Ex. https://votre-societe.jamfcloud.com")),
        Champ("client_id", gettext_lazy("ID du client API"), obligatoire=True),
        Champ("associer_par_code", gettext_lazy("Rattacher les sites par code client"), type="case", defaut=True),
    )
    secrets = (Secret("secret", gettext_lazy("Secret du client API")),)
    synchros = (
        Synchro("appareils", gettext_lazy("Sites et appareils"), sens="entrant", intervalle=360,
                description=_("Sites Jamf, Mac et appareils mobiles, toutes les 6 heures.")),
    )
    urls = "integrations_jamf.urls"
    menu = ((gettext_lazy("Sites et clients"), "jamf_sites"),)
    panneau_client = "integrations_jamf/panneau.html"

    def tester_connexion(self):
        from .api import ClientJamf
        api = ClientJamf(self)
        return (_("Connecté à Jamf Pro %(version)s (%(len)s site(s)).") % {"version": api.version(), "len": len(api.sites())})

    def synchroniser(self, action, journal):
        from .api import ClientJamf
        from .synchro import synchroniser
        if action != "appareils":
            raise ErreurConnecteur((_("Synchronisation inconnue : %(action)s") % {"action": action}))
        synchroniser(ClientJamf(self), self, journal)

    def contexte_client(self, client, request):
        from .models import AppareilJamf
        liens = list(sites().filter(client=client))
        if not liens:
            return None
        appareils = list(AppareilJamf.objects.filter(site__in=liens))
        noms_sites = ", ".join(f"« {l.libelle} »" for l in liens)
        return {"liens": liens, "noms_sites": noms_sites, "appareils": appareils, "silencieux": sum(1 for a in appareils if a.silencieux)}
