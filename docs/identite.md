# Connexion : brancher le fournisseur d'identité

L'équipe se connecte par **OpenID Connect**. Le PSA ne stocke aucun mot de passe : la double
authentification, la politique de mots de passe et le départ d'un collaborateur se gèrent chez le
fournisseur. Les droits sont recalculés à chaque connexion à partir des groupes du compte :

| Groupe (réglable) | Effet |
| --- | --- |
| `PSA - utilisateurs` (`PSA_GROUPE_UTILISATEURS`) | Ouvre l'accès au PSA. Sans lui (ni le suivant), la connexion est refusée. |
| `PSA - administrateurs` (`PSA_GROUPE_ADMINS`) | Tous les droits : réglages, droits d'accès, intégrations. |
| Tout autre groupe (`Commerce`, `Technique`…) | Ouvre les modules choisis dans *Réglages › Droits d'accès*. |

Adresse de retour à déclarer chez le fournisseur : `https://psa.example.com/oidc/callback/`.
Adresse après déconnexion : `https://psa.example.com/admin/login/`.

## Ce que chaque fournisseur permet

| Fonction | Authentik | Keycloak | Entra ID |
| --- | --- | --- | --- |
| Connexion de l'équipe, droits par groupe | Oui | Oui | Oui (rôles d'application) |
| Portail client (connexion des clients) | Oui | Non | Non |
| Invitation des clients au portail, groupes par client | Oui (API) | Non | Non |
| Liste des groupes dans *Droits d'accès* sans attendre une connexion | Oui (API) | Non | Non |

Authentik est donc la référence ; avec Keycloak ou Entra ID, le PSA complet fonctionne pour
l'équipe, les clients écrivant au support par e-mail.

## Authentik (recommandé)

1. *Applications › Providers › Create › OAuth2/OpenID Provider* :
   - type de client **Confidential**, redirection stricte `https://psa.example.com/oidc/callback/` ;
   - clé de signature : le certificat auto-signé d'Authentik (RS256) ;
   - scopes : `openid`, `email`, `profile` (le scope `profile` d'Authentik porte `groups`).
2. *Applications › Create* : nom « Zapram PSA », slug `psa`, fournisseur ci-dessus, lien
   `https://psa.example.com`.
3. **Liaison de groupe obligatoire** sur l'application (*Policy / Group / User Bindings*) :
   `PSA - utilisateurs` et `PSA - administrateurs`. Une application Authentik sans liaison est
   ouverte à tous les comptes.
4. Créer ces deux groupes, et un groupe par métier si vous voulez des droits par module.
5. Exiger la double authentification dans le parcours d'authentification
   (*Flows › default-authentication-flow*, étape `authenticator_validate`, « non configuré :
   forcer l'enrôlement »).
6. Réglages du PSA :

   ```ini
   OIDC_AUTHENTIK_URL=https://idp.example.com/application/o/psa/
   OIDC_RP_CLIENT_ID=<identifiant du fournisseur>
   # secret : sudo psa-secrets ajouter OIDC_RP_CLIENT_SECRET
   ```

### Portail client et invitations (Authentik)

1. Un second fournisseur et une application `support`, redirection
   `https://support.example.com/oidc/callback/`, liés au groupe `Support - clients`.
   Réglages : `SUPPORT_HOTE_PORTAIL`, `SUPPORT_OIDC_AUTHENTIK_URL`, `SUPPORT_OIDC_RP_CLIENT_ID` et le
   secret `SUPPORT_OIDC_RP_CLIENT_SECRET`.
2. Un compte de service `psa-invitations` avec un jeton d'API (secret `SUPPORT_AUTHENTIK_JETON`),
   limité à : voir et créer des utilisateurs, voir les groupes et y ajouter un membre, créer un lien
   de récupération. Le PSA crée alors les comptes clients (externes), les range dans
   `Client - <code>` et leur envoie le lien pour choisir leur mot de passe.
3. Un parcours de récupération (*recovery flow*) réglé sur la marque, sans lequel aucun lien
   d'invitation n'est fourni.
4. Facultatif : la commande `droits_synchroniser` (tâche planifiée horaire) relit les groupes et
   leurs membres avec ce même jeton.

## Keycloak

1. Dans le royaume : *Clients › Create client*, type OpenID Connect, identifiant `psa`,
   *Client authentication* activé, *Standard flow* seul. *Valid redirect URIs* :
   `https://psa.example.com/oidc/callback/` ; *Valid post logout redirect URIs* :
   `https://psa.example.com/admin/login/`.
2. *Client scopes › psa-dedicated › Add mapper › By configuration › Group Membership* :
   nom de la revendication `groups`, **Full group path désactivé**, *Add to ID token* et
   *Add to userinfo* activés.
3. Créer les groupes `PSA - utilisateurs`, `PSA - administrateurs` (et métiers), y placer les
   comptes. Imposer l'OTP (*Authentication › Required actions › Configure OTP*).
4. Réglages du PSA (adresses lues dans
   `https://kc.example.com/realms/<royaume>/.well-known/openid-configuration`) :

   ```ini
   OIDC_OP_AUTHORIZATION_ENDPOINT=https://kc.example.com/realms/<royaume>/protocol/openid-connect/auth
   OIDC_OP_TOKEN_ENDPOINT=https://kc.example.com/realms/<royaume>/protocol/openid-connect/token
   OIDC_OP_USER_ENDPOINT=https://kc.example.com/realms/<royaume>/protocol/openid-connect/userinfo
   OIDC_OP_JWKS_ENDPOINT=https://kc.example.com/realms/<royaume>/protocol/openid-connect/certs
   OIDC_OP_LOGOUT_ENDPOINT=https://kc.example.com/realms/<royaume>/protocol/openid-connect/logout
   OIDC_RP_CLIENT_ID=psa
   # secret (onglet Credentials du client) : sudo psa-secrets ajouter OIDC_RP_CLIENT_SECRET
   ```

## Microsoft Entra ID

Entra envoie les groupes sous forme d'identifiants, pas de noms : le PSA s'appuie donc sur les
**rôles d'application**, dont la valeur est un texte choisi.

1. *Entra ID › App registrations › New registration* : « Zapram PSA », comptes de ce seul
   annuaire, redirection **Web** `https://psa.example.com/oidc/callback/`. *Front-channel logout* :
   `https://psa.example.com/admin/login/`.
2. *Certificates & secrets › New client secret* : la valeur s'enregistre par
   `sudo psa-secrets ajouter OIDC_RP_CLIENT_SECRET` (notez la date d'expiration : à renouveler avant).
3. *App roles › Create app role* (membres : Users/Groups). Les valeurs n'acceptent pas d'espace :
   par exemple `PSA.Utilisateurs`, `PSA.Administrateurs`, `PSA.Commerce`, `PSA.Technique`.
4. *Token configuration › Add optional claim › ID* : `email`.
5. *Enterprise applications › Zapram PSA* : *Assignment required* = Oui, puis *Users and groups* :
   attribuer les rôles aux personnes ou aux groupes. La double authentification se règle par
   l'accès conditionnel.
6. Réglages du PSA (`<locataire>` = identifiant de l'annuaire) :

   ```ini
   OIDC_OP_AUTHORIZATION_ENDPOINT=https://login.microsoftonline.com/<locataire>/oauth2/v2.0/authorize
   OIDC_OP_TOKEN_ENDPOINT=https://login.microsoftonline.com/<locataire>/oauth2/v2.0/token
   OIDC_OP_USER_ENDPOINT=https://graph.microsoft.com/oidc/userinfo
   OIDC_OP_JWKS_ENDPOINT=https://login.microsoftonline.com/<locataire>/discovery/v2.0/keys
   OIDC_OP_LOGOUT_ENDPOINT=https://login.microsoftonline.com/<locataire>/oauth2/v2.0/logout
   OIDC_RP_CLIENT_ID=<Application (client) ID>
   OIDC_CLAIM_GROUPES=roles
   PSA_GROUPE_UTILISATEURS=PSA.Utilisateurs
   PSA_GROUPE_ADMINS=PSA.Administrateurs
   ```

   Les rôles et l'adresse ne figurent que dans le jeton d'identité : le PSA les y lit (après
   vérification de sa signature) quand l'userinfo ne les donne pas.

## Compte de secours

Si le fournisseur est indisponible, un compte local créé par
`python manage.py createsuperuser` se connecte par le formulaire de `/connexion/`. Gardez son mot de passe dans
le coffre, et ne vous en servez pas au quotidien.
