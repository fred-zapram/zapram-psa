"""Connecteur Pennylane de la marketplace des intégrations (Réglages › Intégrations)."""
from integrations.base import Champ, Connecteur, Secret, Synchro
from integrations.registre import enregistrer

from . import finance, services
from .api import URL_DEFAUT, Api
from django.utils.translation import gettext_lazy as _
from django.utils.translation import gettext_lazy

TAUX_TVA = (
    ("FR_200", "20 %"),
    ("FR_100", "10 %"),
    ("FR_55", "5,5 %"),
    ("exempt", _("Exonéré (franchise en base de TVA)")),
)


@enregistrer
class Pennylane(Connecteur):
    code = "pennylane"
    nom = "Pennylane"
    editeur = "Pennylane"
    categorie = gettext_lazy("Comptabilité")
    description = (_("Clients rattachés par leur code client, propositions envoyées en devis, "
                   "factures et reste à payer sur la fiche client."))
    icone = "facture"
    site = "https://www.pennylane.com"
    aide = (gettext_lazy("Jeton à créer dans Pennylane : Paramètres › Connectivité › Développeurs › « Générer un jeton "
            "d'API », nommé « Zapram PSA », API V2 en « Read and write ». Offre Essentiel ou plus, rôle "
            "dirigeant ou expert-comptable. Il n'est montré qu'une fois. Pour essayer sans risque : menu du "
            "profil › « Environnement de test », qui a son propre jeton."))
    module = "commercial"
    champs = (
        Champ("url_api", gettext_lazy("Adresse de l'API"), type="url", defaut=URL_DEFAUT,
              aide=gettext_lazy("À changer seulement pour un autre point d'accès fourni par Pennylane.")),
        Champ("tva", gettext_lazy("Taux de TVA des devis"), type="choix", choix=TAUX_TVA, defaut="FR_200",
              aide=gettext_lazy("Appliqué à chaque ligne des devis créés depuis une proposition, et taux de départ "
                   "de la facturation d'un devis accepté.")),
        Champ("envoi_auto_clients", gettext_lazy("Créer les clients dans Pennylane au besoin"), type="case", defaut=True,
              aide=gettext_lazy("À l'envoi d'une proposition, crée le client chez Pennylane s'il n'y est pas encore.")),
    )
    secrets = (Secret("jeton", gettext_lazy("Jeton d'API"),
                      aide=gettext_lazy("Jeton d'entreprise, droits « Read and write » sur l'API V2.")),)
    SYNCHROS_BASE = (
        Synchro("clients", gettext_lazy("Clients"), sens="entrant", intervalle=60,
                description=_("Lit les clients Pennylane et les rattache aux fiches du PSA par code "
                            "client (référence externe), sinon par SIREN.")),
        Synchro("documents", gettext_lazy("Devis et factures"), sens="entrant", intervalle=30,
                description=_("Copie les devis et factures (montants, statuts, reste à payer). Un devis "
                            "accepté ou refusé dans Pennylane met à jour la proposition du PSA.")),
        Synchro("mensualites", gettext_lazy("Mensualités"), sens="sortant", intervalle=360,
                description=_("Prépare les mensualités dues des devis acceptés et les crée dans Pennylane "
                            "(en brouillon, ou finalisées si l'échéancier le prévoit).")),
    )
    # Option « pennylane » de PSA_OPTIONS : finance complète (lecture seule depuis Pennylane).
    SYNCHROS_FINANCE = (
        Synchro("banque", "Banque", sens="entrant", intervalle=60,
                description="Lit les soldes des comptes bancaires et les opérations des 4 derniers mois."),
        Synchro("fournisseurs", "Factures fournisseurs", sens="entrant", intervalle=60,
                description="Copie les factures d'achat (reste à payer, échéance, statut de paiement)."),
        Synchro("mandats", "Mandats de prélèvement", sens="entrant", intervalle=360,
                description="Lit les mandats SEPA et GoCardless des clients."),
    )

    @property
    def synchros(self):
        return self.SYNCHROS_BASE + (self.SYNCHROS_FINANCE if finance.option_active() else ())

    urls = "integrations_pennylane.urls"
    MENU_BASE = ((gettext_lazy("Factures et devis"), "pennylane_factures"), (gettext_lazy("Clients à rattacher"), "pennylane_clients"))
    MENU_FINANCE = (("Trésorerie", "pennylane_tresorerie"), ("Factures fournisseurs", "pennylane_achats"),
                    ("Export comptable", "pennylane_comptabilite"))
    panneau_client = "integrations_pennylane/panneau.html"

    @property
    def menu(self):
        return self.MENU_BASE + (self.MENU_FINANCE if finance.option_active() else ())

    @property
    def panneau_ticket(self):
        return "integrations_pennylane/panneau_ticket.html" if finance.option_active() else None

    def api(self):
        return Api(self.secret("jeton"), self.reglage("url_api") or URL_DEFAUT)

    def tester_connexion(self):
        moi = self.api().moi()
        societe = (moi.get("company") or {}).get("name") or ""
        personne = " ".join(filter(None, [(moi.get("user") or {}).get("first_name"),
                                          (moi.get("user") or {}).get("last_name")]))
        if societe:
            return (_("Connecté à Pennylane : %(societe)s") % {"societe": societe}) + (f" ({personne})." if personne else ".")
        return _("Connecté à Pennylane.")

    def synchroniser(self, action, journal):
        api = self.api()
        if action == "clients":
            services.synchroniser_clients(api, journal)
        elif action == "documents":
            services.synchroniser_documents(api, journal)
        elif action == "mensualites":
            services.emettre_mensualites(api, journal, bool(self.reglage("envoi_auto_clients", True)))
        elif action in ("banque", "fournisseurs", "mandats") and finance.option_active():
            {"banque": finance.synchroniser_banque, "fournisseurs": finance.synchroniser_fournisseurs,
             "mandats": finance.synchroniser_mandats}[action](api, journal)

    def contexte_client(self, client, request):
        from .models import Document
        documents = list(Document.objects.filter(client=client)[:50])
        total, retards = services.encours(client)
        return {
            "lien": services.lien_de(client),
            "factures": [d for d in documents if d.genre == Document.Genre.FACTURE][:8],
            "devis": [d for d in documents if d.genre == Document.Genre.DEVIS][:5],
            "reste": total,
            "retards": retards,
            "finance": finance.option_active(),
            "mandat": finance.mandat_actif(client) if finance.option_active() else None,
        }

    def contexte_ticket(self, ticket, request):
        """Option « pennylane » : bandeau d'impayés du client du ticket (rien s'il est à jour)."""
        alerte = finance.alerte_impayes(getattr(ticket, "client", None))
        return {"alerte": alerte} if alerte else None
