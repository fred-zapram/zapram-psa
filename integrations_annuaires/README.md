# Annuaires clients

Contacts de chaque client tenus à jour depuis son annuaire. Une source par client (fiche client › Annuaire).

| Type | Sens | Authentification | Fichiers |
|---|---|---|---|
| Microsoft 365 / Entra ID | le PSA lit (Graph, toutes les heures) | appli multi-locataire de la société, `INTEGRATION_ANNUAIRES_ENTRA_SECRET` | `entra.py` |
| Google Workspace | le PSA lit (Admin SDK) | compte de service de la société, `INTEGRATION_ANNUAIRES_GOOGLE_CLE` | `google.py` |
| SCIM 2.0 (Okta, JumpCloud, Authentik…) | l'IDP pousse | jeton par client, empreinte SHA-256 seulement | `scim.py` |
| Active Directory sur site | script Datto RMM pousse en SCIM | même jeton (variable sécurisée Datto) | `scripts/Synchroniser-AnnuaireZapram.ps1` |

Règles communes dans `commun.py` : correspondance par identifiant fixe de l'annuaire puis par e-mail,
valeurs vides jamais recopiées, départ = `Contact.parti_le` + accès portail coupé, liste vide refusée.
Mise en service : DEPLOIEMENT.md, section 16.
