# Connecteur Mosyle (MDM Apple)

Montre sur la fiche d'un client (panneau « Appareils Apple », module Support) ses Mac, iPhone, iPad
et Apple TV gérés dans Mosyle : nom, modèle, numéro de série, système, utilisateur, disque, dernier
contact. Un appareil sans contact depuis 30 jours est signalé « Silencieux ».

## Mise en service

1. Mosyle Business : Organisation › API Integration, activer l'API, créer un jeton d'accès.
   Créer un administrateur dédié « Zapram PSA » (lecture seule) : l'API exige son e-mail et son mot de passe.
2. Ranger le jeton et le mot de passe dans votre coffre à secrets, puis les déclarer en variables
   d'environnement secrètes `INTEGRATION_MOSYLE_JETON` et `INTEGRATION_MOSYLE_MOT_DE_PASSE`, puis redéployer.
3. Réglages › Intégrations › Mosyle : e-mail de l'administrateur, « Tester », puis activer.
4. Fiche client › « Relier à Mosyle » :
   - **Compte Mosyle de la société** : les appareils du client portent dans Mosyle le tag de son code client
     (`CUAAMM-XXXX`) ou l'étiquette choisie ;
   - **Compte dédié au client** : élément « Mosyle API » de son coffre 1Password (champs `accessToken`,
     `username`, `password`), lu par 1Password Connect à chaque synchro et jamais enregistré.

Synchronisation automatique toutes les 6 heures (tâche `integrations_synchroniser`), ou bouton
« Synchroniser » du panneau (ce client seulement). Lecture seule : rien n'est écrit dans Mosyle.

## API

`api.py` : POST `/login` (jeton d'accès + e-mail + mot de passe) renvoie un JWT dans l'en-tête
`Authorization` (≈ 24 h), puis POST `/listdevices` par système (`mac`, `ios`, `tvos`, `visionos`),
200 appareils par page. Les sources publiques divergent sur quelques détails ; le client envoie le
jeton en en-tête et dans le corps et accepte les deux formes de réponse. À vérifier au premier essai réel.
