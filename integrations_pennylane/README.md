# Connecteur Pennylane

Facturation dans Pennylane (API publique v2), branchée sur la marketplace des intégrations
(*Réglages › Intégrations › Pennylane*). Pennylane fait foi : devis et factures s'y créent, s'y numérotent
et s'y envoient. Le PSA garde une copie de lecture pour la fiche client.

## Ce que fait le connecteur

| Sens | Quoi | Quand |
| --- | --- | --- |
| Pennylane → PSA | Clients Pennylane, rattachés aux fiches par **code client** (`external_reference` = `CUAAMM-XXXX`), sinon par SIREN (`reg_no`) s'il est unique ; les autres attendent dans *Clients à rattacher* | toutes les heures |
| Pennylane → PSA | Devis et factures : numéro, dates, statut, montants HT/TTC, reste à payer. Un devis accepté ou refusé dans Pennylane passe la proposition envoyée du PSA à « Acceptée » ou « Refusée ». Un document supprimé là-bas disparaît du PSA | toutes les 30 min |
| PSA → Pennylane | Bouton *Envoyer / Mettre à jour* du panneau Facturation de la fiche client : crée le client (avec son code client en référence) ou met à jour nom, adresse du premier site, SIREN, e-mail, téléphone | à la demande |
| PSA → Pennylane | Factures préparées dans *Facturation* (acompte, solde, totale, mensualité, avoir) : *Brouillon Pennylane* ou *Émettre* (finalisée et numérotée), puis *Finaliser* pour un brouillon ; référence externe = référence PSA, sans doublon en cas de nouvel essai. Numéro, statut et paiement reviennent avec la synchro *Devis et factures* | à la demande |
| PSA → Pennylane | Mensualités dues des échéanciers actifs, préparées puis envoyées (brouillon ou finalisées selon l'échéancier) | toutes les 6 h |
| PSA → Pennylane | Bouton *Devis Pennylane* d'une proposition : crée le devis avec ses lignes (prix HT, taux de TVA réglable, lignes mensuelles marquées « (mensuel) »), le numéro de proposition en référence ; crée le client au besoin | à la demande |

Le PDF s'ouvre depuis le PSA : son adresse chez Pennylane n'est valable que 30 minutes, elle est donc
redemandée à chaque clic et jamais enregistrée. Écrans réservés au module **Commercial** (groupe Sales).

## Mise en service

1. Pennylane, offre Essentiel ou plus : *Paramètres › Connectivité › Développeurs › Générer un jeton d'API*,
   nom « Zapram PSA », API V2 « Read and write », durée illimitée (ou 12 mois, à renouveler).
2. Jeton rangé dans votre coffre à secrets, puis déclaré en variable d'environnement secrète
   `INTEGRATION_PENNYLANE_JETON`, et redémarrer le PSA.
3. *Réglages › Intégrations › Pennylane* : *Tester la connexion*, activer, lancer *Clients* puis
   *Devis et factures*. La tâche planifiée commune `integrations_synchroniser` fait la suite.
4. Les clients déjà saisis dans Pennylane sans code client : les rattacher dans *Clients à rattacher*
   (ou mettre leur code client en référence externe dans Pennylane).

Pour un essai sans risque : environnement de test Pennylane (menu du profil), avec son propre jeton.

## Code

`api.py` (appels, pagination par curseur, 429 avec `retry-after`, messages d'erreur en français, jamais le
jeton), `services.py` (règles de correspondance et d'envoi), `connecteur.py` (déclaration dans la
marketplace), `models.Document` (copie des devis et factures). Les correspondances client sont des
`integrations.models.LienExterne` (`integration="pennylane"`, `genre="client"`). Tests : fausse API
Pennylane en mémoire, aucun appel réseau (`python manage.py test integrations_pennylane`).

Limites connues de l'API v2 (décembre 2026) : pas de webhook pour les factures, devis ou paiements (lecture
périodique) ; `external_reference` d'un client n'est fixé qu'à la création.
