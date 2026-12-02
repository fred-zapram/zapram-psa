# Connecteur Ingram Micro

API Reseller v6 d'Ingram Micro (Xvantage), https://developer.ingrammicro.com/reseller.
Module du PSA : **Produits/Services** (groupe Authentik « Office »). Catégorie de la marketplace : « Grossistes ».

## Ce qu'il fait

- **Catalogue** (`/integrations/ingram/`) : recherche par mot-clé ou référence, puis prix d'achat HT,
  prix public et stock (par entrepôt) lus en direct (`GET /resellers/v6/catalog`,
  `POST /resellers/v6/catalog/priceandavailability`, 50 références par appel). Rien n'est recopié en base.
- **Commandes et suivi** (synchro toutes les heures) : `GET /resellers/v6/orders/search` (3 pages de 100
  par défaut), puis `GET /resellers/v6.1/orders/{n°}` pour les commandes en cours ou nouvelles : lignes,
  transporteurs, numéros et liens de suivi. Modèle `CommandeIngram`.
- **Rattachement au client** : code client `CUAAMM-XXXX` écrit dans la référence de commande, sinon
  correspondance « client final » ↔ client (`LienExterne(integration="ingram", genre="client")`), posée
  une fois depuis la page d'une commande et réutilisée ensuite.
- **Fiche client** : panneau « Commandes Ingram Micro » (8 dernières, statut, lien de suivi).

## Mise en service

1. developer.ingrammicro.com : créer l'application « Zapram PSA » sur le compte revendeur Ingram Micro
   France, abonnée à l'API Reseller v6. Elle donne un Client ID et un Client Secret (bac à sable d'abord,
   production après validation par Ingram).
2. Ranger les deux valeurs dans votre coffre à secrets.
3. Variables d'environnement secrètes : `INTEGRATION_INGRAM_CLIENT_ID`, `INTEGRATION_INGRAM_CLIENT_SECRET`,
   puis redéploiement.
4. Réglages › Intégrations › Ingram Micro : numéro de compte revendeur (en-tête `IM-CustomerNumber`),
   pays `FR`, environnement (bac à sable ou production), puis « Tester la connexion » et activer.

## Détails techniques

- Jeton OAuth 2 « client credentials » (`POST /oauth/oauth20/token`), gardé en cache moins de 24 h et
  renouvelé une fois si l'API répond 401.
- En-têtes : `IM-CustomerNumber`, `IM-CountryCode`, `IM-CorrelationID` (32 caractères, unique par appel),
  `IM-SenderID`.
- Bac à sable : préfixe `/sandbox` devant les chemins de l'API.
- Les réponses sont lues en camelCase avec repli sur le snake_case des SDK (`api.val`).
- Tests : `python manage.py test integrations_ingram` (réponses simulées, aucun appel réseau).
