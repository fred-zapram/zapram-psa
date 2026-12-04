"""Connecteur Microsoft Intune : parc Windows, Mac, iPhone et Android des clients sur leur fiche."""
from integrations.base import Champ, Connecteur, ErreurConnecteur, Secret, Synchro
from integrations.registre import enregistrer

from .models import CODE, locataires
from django.utils.translation import gettext_lazy as _
from django.utils.translation import gettext_lazy


@enregistrer
class Intune(Connecteur):
    code = CODE
    nom = gettext_lazy("Microsoft Intune")
    editeur = "Microsoft"
    categorie = gettext_lazy("Gestion des appareils (MDM)")
    description = (_("Postes Windows et Mac, iPhone et Android gérés par Intune chez chaque client, sur sa fiche : "
                   "modèle, utilisateur, conformité, chiffrement, dernière synchro."))
    icone = "ordinateur"
    site = "https://learn.microsoft.com/mem/intune/"
    aide = (gettext_lazy("Une seule application pour le PSA dans Entra ID (portail Azure › Inscriptions d'applications), "
            "« multilocataire », avec la permission d'application Microsoft Graph "
            "DeviceManagementManagedDevices.Read.All. Créez un secret client : il va dans le coffre puis dans "
            "les secrets du serveur, jamais ici. Pour chaque client, ajoutez l'ID de son locataire dans l'écran « Locataires » "
            "et faites approuver l'application par son administrateur avec le lien de consentement."))
    module = "support"
    champs = (
        Champ("client_id", gettext_lazy("ID d'application (client)"), obligatoire=True,
              aide=gettext_lazy("Inscriptions d'applications › votre application › Vue d'ensemble.")),
    )
    secrets = (Secret("secret", gettext_lazy("Secret client de l'application")),)
    synchros = (
        Synchro("appareils", gettext_lazy("Appareils des clients"), sens="entrant", intervalle=360,
                description=_("Appareils gérés de chaque locataire rattaché à un client, toutes les 6 heures.")),
    )
    urls = "integrations_intune.urls"
    menu = ((gettext_lazy("Locataires"), "intune_locataires"),)
    panneau_client = "integrations_intune/panneau.html"

    def lien_consentement(self, locataire):
        return (f"https://login.microsoftonline.com/{locataire}/adminconsent"
                f"?client_id={self.reglage('client_id')}")

    def tester_connexion(self):
        from .api import ClientGraph
        lien = locataires().filter(client__isnull=False).first()
        if lien is None:
            raise ErreurConnecteur(_("Aucun locataire rattaché à un client : ajoutez-en un dans « Locataires »."))
        api = ClientGraph(self, lien.id_externe)
        nb = sum(1 for _x in zip(range(5), api.appareils(limite_pages=1)))
        return (_("Connecté au locataire de %(client)s (%(nb)s appareil(s) lu(s) sur la première page).") % {"client": lien.client, "nb": nb})

    def synchroniser(self, action, journal):
        from .synchro import synchroniser
        if action != "appareils":
            raise ErreurConnecteur((_("Synchronisation inconnue : %(action)s") % {"action": action}))
        synchroniser(self, journal)

    def contexte_client(self, client, request):
        from .models import AppareilIntune
        liens = list(locataires().filter(client=client))
        if not liens:
            return None
        appareils = list(AppareilIntune.objects.filter(locataire__in=liens))
        return {"liens": liens, "appareils": appareils,
                "non_conformes": sum(1 for a in appareils if a.conformite_affichee[0] == "alerte"),
                "silencieux": sum(1 for a in appareils if a.silencieux)}
