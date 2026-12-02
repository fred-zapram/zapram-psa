"""Connecteurs factices pour les tests (enregistrés seulement quand ce module est importé)."""
from integrations.base import Champ, Connecteur, ErreurConnecteur, Secret, Synchro
from integrations.registre import enregistrer


@enregistrer
class ConnecteurFactice(Connecteur):
    code = "factice"
    nom = "Factice"
    editeur = "Exemple"
    categorie = "Tests"
    description = "Connecteur de test."
    module = "support"
    champs = (Champ("url_api", "Adresse de l'API", type="url", obligatoire=True),
              Champ("compte", "Compte", defaut="principal"),
              Champ("annuaire", "Synchroniser l'annuaire", type="case"))
    secrets = (Secret("jeton", "Jeton d'API"),)
    synchros = (Synchro("clients", "Clients", intervalle=60), Synchro("factures", "Factures", sens="sortant"))
    urls = "integrations.tests.urls_factice"
    panneau_client = "integrations/tests/panneau_factice.html"

    panne = False
    appels = []

    def tester_connexion(self):
        if self.panne:
            raise ErreurConnecteur("Serveur injoignable.")
        return f"Connecté à {self.reglage('url_api')}."

    def synchroniser(self, action, journal):
        type(self).appels.append(action)
        if self.panne:
            raise ErreurConnecteur("Panne pendant la synchro.")
        journal.cree(2)
        journal.maj()
        if action == "factures":
            journal.erreur("Facture F-1 refusée.")

    def contexte_client(self, client, request):
        if client.nom.startswith("Sans"):
            return None
        return {"texte": f"Panneau factice de {client.nom}"}
