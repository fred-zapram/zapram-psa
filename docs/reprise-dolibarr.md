# Reprendre les données d'un Dolibarr

Option `reprise_dolibarr`, à lancer une fois au moment de quitter Dolibarr. La reprise lit
Dolibarr sans jamais y écrire.

| Dolibarr | Zapram PSA |
| --- | --- |
| Produits et services | Catalogue des articles (référence, libellé, prix HT, TVA, EAN, actif) |
| Tiers clients et prospects | Clients (statut, type, SIREN, e-mail, téléphone, notes) et leur site principal |
| Tiers fermés | Anciens clients |
| Tiers seulement fournisseurs | Ignorés |
| Contacts | Contacts rattachés à leur client ; un contact désactivé est marqué « parti » |
| Contrats | Contrats (type choisi par `--type-contrat`), chaque ligne devient un service couvert |
| Parc (CSV à part) | Appareils du client |

Les codes clients Dolibarr au masque par défaut CUAAMM-XXXX, le même que celui du PSA, sont
gardés tels quels (dossiers Nextcloud et documents déjà émis restent valables) ; les nouveaux
clients continuent après le plus grand numéro repris. Un code d'un autre format, ou déjà pris,
est remplacé par un nouveau code, signalé dans le rapport ; `--nouveaux-codes` renumérote tout.
Le code Dolibarr est toujours copié dans l'« ancien numéro client ». Les contrats en brouillon
sont ignorés. Les factures ne sont pas reprises : elles restent dans la comptabilité.

## Préparer

1. Dans Dolibarr, activer le module « API REST » et créer une clé d'API pour un utilisateur qui a
   seulement le droit de lire les tiers, contacts, contrats et produits.
2. Sur le serveur du PSA, ajouter `reprise_dolibarr` à `PSA_OPTIONS`, renseigner
   `PSA_DOLIBARR_URL` et ranger la clé : `sudo psa-secrets ajouter PSA_DOLIBARR_CLE_API`.
3. Facultatif : le parc n'existe pas dans Dolibarr de base. S'il est tenu ailleurs (module
   complémentaire, tableur), l'exporter en CSV avec les colonnes `tiers` (identifiant ou code
   client Dolibarr), `type`, `nom`, `modèle`, `numéro de série`, `système`, `utilisateur`, `notes`.

## Lancer

Avec Docker Compose, préfixer chaque commande de `docker compose exec psa`.

```sh
# 1. Archive de Dolibarr en JSON (à conserver) :
python manage.py dolibarr_reprendre --exporter /app/media/reprise-dolibarr
# 2. Essai à blanc : rapport complet, rien n'est enregistré
python manage.py dolibarr_reprendre --dossier /app/media/reprise-dolibarr --parc /app/media/parc.csv
# 3. Reprise réelle, après lecture du rapport
python manage.py dolibarr_reprendre --dossier /app/media/reprise-dolibarr --parc /app/media/parc.csv --appliquer
```

Options : `--rapport rapport.csv` (une ligne par objet, à relire dans un tableur),
`--nouveaux-codes`, `--sans-prospects`, `--type-contrat maintenance|forfait|regie|heures`,
`--mettre-a-jour` (remplace les champs déjà remplis ; par défaut la reprise ne complète que les
champs vides).

Relancer la reprise ne crée aucun doublon : chaque objet repris est noté (Dolibarr → PSA). Une
fiche déjà saisie dans le PSA est retrouvée par ancien numéro, SIREN ou nom, puis complétée.

Une fois la reprise faite, retirer `reprise_dolibarr` de `PSA_OPTIONS` et supprimer le secret.
