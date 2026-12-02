"""Connecteur Datto RMM : parc des clients sur leur fiche, alertes de supervision vers les tickets."""
from integrations.base import Champ, Connecteur, ErreurConnecteur, Secret, Synchro
from integrations.registre import enregistrer

from .api import PLATEFORMES, ClientDatto
from .models import CODE, Priorite

PRIORITES_SEUIL = tuple((p.value, p.label) for p in Priorite if p.value not in ("Unknown",))


@enregistrer
class DattoRMM(Connecteur):
    code = CODE
    nom = "Datto RMM"
    editeur = "Kaseya (Datto)"
    categorie = "Supervision"
    description = ("Postes et serveurs supervisés de chaque client sur sa fiche ; "
                   "les alertes ouvrent des tickets dans le support.")
    icone = "integration"
    site = "https://www.datto.com/products/rmm/"
    aide = ("Dans Datto RMM : Setup › Global Settings › Access Control, activer l'accès à l'API. "
            "Puis Setup › Users, choisir un utilisateur dédié (droits en lecture suffisent, plus « résoudre "
            "les alertes » si l'option est cochée) et « Generate API Keys ». Le secret ne s'affiche qu'une "
            "fois : le ranger aussitôt dans le coffre. Générer de nouvelles clés annule les anciennes. "
            "Pour rattacher un site Datto à un client, mettre son code client (CUAAMM-XXXX) dans le nom "
            "ou la description du site, ou choisir le client dans l'écran « Sites ».")
    module = "support"
    champs = (
        Champ("plateforme", "Plateforme", type="choix", obligatoire=True, defaut="merlot",
              choix=tuple(PLATEFORMES.items()),
              aide="Le début de l'adresse de connexion à Datto RMM, ex. merlot.rmm.datto.com."),
        Champ("creer_tickets", "Créer des tickets depuis les alertes", type="case", defaut=True),
        Champ("priorite_minimale", "Priorité minimale pour un ticket", type="choix", defaut="Moderate",
              choix=PRIORITES_SEUIL,
              aide="Les alertes moins graves restent visibles sur la fiche client sans ouvrir de ticket."),
        Champ("tickets_sans_client", "Tickets aussi pour les sites sans client", type="case", defaut=False,
              aide="Le ticket arrive alors « à qualifier », sans client."),
        Champ("resoudre_tickets", "Résoudre le ticket quand l'alerte disparaît", type="case", defaut=True,
              aide="Seulement si personne n'a encore touché au ticket (statut Nouveau)."),
        Champ("resoudre_alertes", "Résoudre l'alerte dans Datto quand le ticket est résolu", type="case",
              defaut=False),
        Champ("associer_par_code", "Rattacher les sites par code client", type="case", defaut=True,
              aide="Un site dont le nom ou la description contient CUAAMM-XXXX est rattaché à ce client, "
                   "sauf s'il a été rattaché à la main."),
    )
    secrets = (
        Secret("cle", "Clé d'API (API Key)"),
        Secret("secret", "Clé secrète d'API (API Secret Key)"),
    )
    synchros = (
        Synchro("alertes", "Alertes vers tickets", sens="deux", intervalle=5,
                description="Alertes ouvertes, tickets créés, alertes disparues."),
        Synchro("parc", "Sites et appareils", sens="entrant", intervalle=60,
                description="Sites Datto, appareils, état de l'antivirus et des correctifs."),
    )
    urls = "integrations_datto.urls"
    menu = (("Sites et clients", "datto_sites"), ("Alertes", "datto_alertes"))
    panneau_client = "integrations_datto/panneau.html"

    def api(self):
        return ClientDatto(self.reglage("plateforme"), self.secret("cle"), self.secret("secret"))

    def tester_connexion(self):
        api = self.api()
        compte = api.compte()
        nom = compte.get("name") or compte.get("uid") or "compte inconnu"
        appareils = (compte.get("devicesStatus") or {}).get("numberOfDevices")
        suite = f", {appareils} appareil(s)" if appareils is not None else ""
        return f"Connecté au compte Datto RMM « {nom} » ({self.reglage('plateforme')}{suite})."

    def synchroniser(self, action, journal):
        from . import synchro
        if action == "parc":
            return synchro.synchroniser_parc(self.api(), self, journal)
        if action == "alertes":
            return synchro.synchroniser_alertes(self.api(), self, journal)
        raise ErreurConnecteur(f"Synchronisation inconnue : {action}")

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
