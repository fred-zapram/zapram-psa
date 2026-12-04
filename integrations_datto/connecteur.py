"""Connecteur Datto RMM : parc des clients sur leur fiche, alertes de supervision vers les tickets."""
from integrations.base import Champ, Connecteur, ErreurConnecteur, Secret, Synchro
from integrations.registre import enregistrer

from .api import PLATEFORMES, ClientDatto
from .models import CODE, Priorite
from django.utils.translation import gettext_lazy as _
from django.utils.translation import gettext_lazy

PRIORITES_SEUIL = tuple((p.value, p.label) for p in Priorite if p.value not in ("Unknown",))


@enregistrer
class DattoRMM(Connecteur):
    code = CODE
    nom = gettext_lazy("Datto RMM")
    editeur = gettext_lazy("Kaseya (Datto)")
    categorie = gettext_lazy("Supervision")
    description = (_("Postes et serveurs supervisés de chaque client sur sa fiche ; "
                   "les alertes ouvrent des tickets dans le support."))
    icone = "integration"
    site = "https://www.datto.com/products/rmm/"
    aide = (gettext_lazy("Dans Datto RMM : Setup › Global Settings › Access Control, activer l'accès à l'API. "
            "Puis Setup › Users, choisir un utilisateur dédié (droits en lecture suffisent, plus « résoudre "
            "les alertes » si l'option est cochée) et « Generate API Keys ». Le secret ne s'affiche qu'une "
            "fois : le ranger aussitôt dans le coffre. Générer de nouvelles clés annule les anciennes. "
            "Pour rattacher un site Datto à un client, mettre son code client (CUAAMM-XXXX) dans le nom "
            "ou la description du site, ou choisir le client dans l'écran « Sites »."))
    module = "support"
    champs = (
        Champ("plateforme", gettext_lazy("Plateforme"), type="choix", obligatoire=True, defaut="merlot",
              choix=tuple(PLATEFORMES.items()),
              aide=gettext_lazy("Le début de l'adresse de connexion à Datto RMM, ex. merlot.rmm.datto.com.")),
        Champ("creer_tickets", gettext_lazy("Créer des tickets depuis les alertes"), type="case", defaut=True),
        Champ("priorite_minimale", gettext_lazy("Priorité minimale pour un ticket"), type="choix", defaut="Moderate",
              choix=PRIORITES_SEUIL,
              aide=gettext_lazy("Les alertes moins graves restent visibles sur la fiche client sans ouvrir de ticket.")),
        Champ("tickets_sans_client", gettext_lazy("Tickets aussi pour les sites sans client"), type="case", defaut=False,
              aide=gettext_lazy("Le ticket arrive alors « à qualifier », sans client.")),
        Champ("resoudre_tickets", gettext_lazy("Résoudre le ticket quand l'alerte disparaît"), type="case", defaut=True,
              aide=gettext_lazy("Seulement si personne n'a encore touché au ticket (statut Nouveau).")),
        Champ("resoudre_alertes", gettext_lazy("Résoudre l'alerte dans Datto quand le ticket est résolu"), type="case",
              defaut=False),
        Champ("associer_par_code", gettext_lazy("Rattacher les sites par code client"), type="case", defaut=True,
              aide=gettext_lazy("Un site dont le nom ou la description contient CUAAMM-XXXX est rattaché à ce client, "
                   "sauf s'il a été rattaché à la main.")),
    )
    secrets = (
        Secret("cle", gettext_lazy("Clé d'API (API Key)")),
        Secret("secret", gettext_lazy("Clé secrète d'API (API Secret Key)")),
    )
    synchros = (
        Synchro("alertes", gettext_lazy("Alertes vers tickets"), sens="deux", intervalle=5,
                description=_("Alertes ouvertes, tickets créés, alertes disparues.")),
        Synchro("parc", gettext_lazy("Sites et appareils"), sens="entrant", intervalle=60,
                description=_("Sites Datto, appareils, état de l'antivirus et des correctifs.")),
    )
    urls = "integrations_datto.urls"
    menu = ((gettext_lazy("Sites et clients"), "datto_sites"), (_("Alertes"), "datto_alertes"))
    panneau_client = "integrations_datto/panneau.html"

    def api(self):
        return ClientDatto(self.reglage("plateforme"), self.secret("cle"), self.secret("secret"))

    def tester_connexion(self):
        api = self.api()
        compte = api.compte()
        nom = compte.get("name") or compte.get("uid") or _("compte inconnu")
        appareils = (compte.get("devicesStatus") or {}).get("numberOfDevices")
        suite = (_(", %(appareils)s appareil(s)") % {"appareils": appareils}) if appareils is not None else ""
        return (_("Connecté au compte Datto RMM « %(nom)s » (%(reglage)s%(suite)s).") % {"nom": nom, "reglage": self.reglage('plateforme'), "suite": suite})

    def synchroniser(self, action, journal):
        from . import synchro
        if action == "parc":
            return synchro.synchroniser_parc(self.api(), self, journal)
        if action == "alertes":
            return synchro.synchroniser_alertes(self.api(), self, journal)
        raise ErreurConnecteur((_("Synchronisation inconnue : %(action)s") % {"action": action}))

    def contexte_client(self, client, request):
        from .models import AlerteDatto, AppareilDatto, sites
        sites_client = list(sites().filter(client=client))
        if not sites_client:
            return None
        appareils = list(AppareilDatto.objects.filter(site__in=sites_client).select_related("site"))
        alertes = list(AlerteDatto.objects.filter(site__in=sites_client, resolue_le__isnull=True)
                       .select_related("ticket", "appareil")[:8])
        return {"sites": sites_client, "appareils": appareils, "alertes": alertes,
                "hors_ligne": sum(1 for a in appareils if not a.en_ligne),
                "a_surveiller": sum(1 for a in appareils
                                    if a.antivirus_affiche[0] == "alerte" or a.correctifs_affiches[0] == "alerte")}
