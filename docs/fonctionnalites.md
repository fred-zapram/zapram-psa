# Fonctionnalités et règles métier

Ce document décrit les écrans et les règles codées dans Zapram PSA. Pour installer, voir le
[README](../README.md).

## Écrans

L'espace de travail est à la racine du site ; `/admin/` ne sert plus qu'aux réglages.

- **Tableau de bord** : relances du jour et en retard, pipeline par étape, prévision pondérée par mois, nouvelles pistes, affaires endormies, transformation par source.
- **Pipeline** : colonnes par étape, glisser-déposer. Gagnée : la société passe cliente et le contrat se crée pré-rempli. Perdue : motif obligatoire.
- **Pistes** : tri des demandes, conversion en affaire (crée la fiche société et le contact).
- **Propositions** : lignes tirées du catalogue, versions, statuts ; « envoyée » crée la relance à 10 jours (`RELANCE_PROPOSITION_JOURS`).
- **Sociétés** : fiche à 360° (affaires, relances, contacts, sites et déplacement, contrats, frise de l'historique).
- **Contacts, contrats, déplacements** (grille et calculette).
- **Annuaire des entreprises** (`clients/annuaire.py`) : « Nouvelle société » se préremplit depuis l'API Recherche d'entreprises de l'État (gratuite, sans clé) ; « Mettre à jour » sur une fiche relit secteur, effectif et siège à partir du SIREN. Le conteneur doit pouvoir joindre `recherche-entreprises.api.gouv.fr` en HTTPS ; sinon la saisie manuelle reste possible.

Pour un nouvel écran : étendre `espace/base.html`, réutiliser les classes de `crm.css`
(`entete`, `panneau`, `tableau`, `liste`, `pastille`, `bouton`, `onglets`, `frise`, `kanban`)
et les balises de `espace/templatetags/espace.py` (`icone`, `pastille`, `euros`, `relatif`).

## Chrono

En ouvrant un ticket de service (incident ou demande, réglage `CHRONO_TYPES_INVITATION`) encore ouvert,
le PSA propose de lancer le chrono. Il tourne côté serveur : il continue si l'on change de page, et la pastille
de l'en-tête le rappelle partout. Un seul chrono tourne à la fois par personne (en démarrer un met l'autre en pause).
À l'arrêt, la durée réelle (modifiable) devient une saisie de temps, décomptée au quart d'heure, une heure au moins
sur place, sur le forfait du client. Une réponse au client peut aussi « compter le chrono ».

Pour une autre fiche (tâche de projet…) : `chrono.cibles.enregistrer(Modele, libelle=…, url=…, consigner=…)` dans
le `ready()` de l'app, puis `{% load chrono %}{% chrono_panneau objet %}` dans le gabarit.

## Facturation (le PSA prépare, Pennylane émet)

Le PSA calcule les factures, Pennylane les numérote (numérotation continue
et unique), y met les mentions légales réglées chez lui, produit le PDF et les envoie. Le PSA ne fabrique
jamais de numéro de facture ; sa référence (`P2027-004-AC1`, `-SOL`, `-FAC`, `-M20270101`, `-AV1`) est
la référence externe chez Pennylane, ce qui évite les doublons si un envoi est relancé.

- **Devis accepté** (à la main, par Pennylane ou par la signature) : l'échéancier s'ouvre et la facture
  d'acompte (30 % du ponctuel HT par défaut, `FACTURATION_ACOMPTE_POURCENTAGE`) attend « à émettre ».
  Rien ne part chez Pennylane sans un clic.
- **Acomptes** : un ou plusieurs, 100 % au plus. **Solde** : reprend les lignes ponctuelles du devis et
  déduit chaque acompte en citant son numéro, donc les acomptes doivent être émis avant. Sans acompte,
  c'est une **facture totale**.
- **Mensualités** (lignes « mensuel » du devis) : à partir de la date de début de l'échéancier, à échoir
  ou à terme échu, jusqu'à la date de fin. La synchro Pennylane « Mensualités » (toutes les 6 h) les
  prépare et les envoie en brouillon, ou finalisées si l'échéancier le prévoit.
- **Avoir** : seule correction d'une facture émise (lignes en négatif, `credited_invoice_id` chez Pennylane).
  Une facture pas encore émise se modifie ou s'abandonne.
- Écrans sous `/facturation/` (module Commercial) ; panneau *Facturation* sur la fiche d'un devis accepté.
- Avant la première facture réelle : régler dans Pennylane la numérotation des factures, les mentions
  (pénalités de retard, indemnité forfaitaire de 40 € entre pros, escompte) et le modèle de PDF.

## Droits d'accès par module

Chaque groupe de la barre latérale est un module (`droits/modules.py`) : Relation client, Commercial,
Support, Documentation, Projet, Produits/Services. Un module s'ouvre à tous ou à des groupes du fournisseur d'identité, réglés par un
administrateur dans *Réglages › Droits d'accès* (`/reglages/droits/`), qui synchronise aussi les groupes
et leurs membres depuis l'API d'Authentik (avec un autre fournisseur, les groupes sont relus à chaque connexion). Le menu, le bouton « Nouveau », le tableau de bord, la fiche
client et la recherche n'affichent que les modules ouverts, et `droits.middleware` refuse (403) les adresses
des autres. Dans un gabarit : `{% if 'commercial' in modules %}`. Un nouveau module = une ligne dans
`CATALOGUE` (avec ses débuts d'adresse) ; sa ligne de réglage se crée au `migrate` suivant. Un module
qui dépend d'une option d'installation (`option=` dans `CATALOGUE`, voir `PSA_OPTIONS`) n'existe pour
personne tant que l'option n'est pas activée : ses adresses répondent 404.

Chacun range les modules de sa barre latérale comme il veut : glisser le titre du module (souris ou doigt),
ou flèches haut et bas quand le titre a le focus. L'ordre est enregistré par personne (`PreferenceMenu`,
`/preferences/menu/`), donc le même sur ordinateur et sur téléphone.

## Achats et stock (option `achats_stock`)

Activé par `PSA_OPTIONS=achats_stock`. Module « Achats et stock » (`/achats/`), application `achats`.

- **Fournisseurs** : coordonnées, SIREN, TVA, devise, notre n° client, délai. Un article peut avoir un
  prix et une référence chez plusieurs fournisseurs (`ArticleFournisseur`), dans la devise du fournisseur.
- **À commander** (`/achats/besoins/`) : les lignes « à commander » des bons de commande ouverts qui ne
  sont dans aucune commande fournisseur. On coche celles d'un fournisseur : une seule commande en
  brouillon, les quantités d'un même article additionnées en une ligne reliée à toutes les lignes
  clients qu'elle sert (une commande fournisseur peut donc servir plusieurs bons de commande). Le prix
  vient du tarif du fournisseur, sinon du prix d'achat de l'article.
- **Commande passée** : les lignes clients servies passent « Commandé » avec le n° de commande du
  fournisseur et le bon de commande passe « En cours ». Annuler une commande passée les remet « À commander ».
- **Devises** : prix saisis dans la devise de la commande ; le taux de change de la commande
  (valeur d'une unité dans la devise principale de l'installation) donne le coût des articles reçus.
- **Réception** : partielle ou complète, dans un entrepôt, avec le n° du BL fournisseur et les n° de
  série. Les articles du catalogue de type produit entrent en stock à leur coût dans la devise principale. Une ligne
  entièrement reçue passe les lignes clients servies en « Reçu ». On ne reçoit pas plus que commandé.
- **Stock** : somme des mouvements (réception, livraison, transfert, inventaire), par entrepôt.
  Valorisation au coût moyen pondéré des entrées valorisées. Par article : stock minimum (alerte),
  emplacement, suivi par n° de série (obligatoire alors à chaque réception, livraison et transfert).
  Inventaire = ramener le stock d'un entrepôt à la quantité comptée.
- **Bons de livraison** : préparés depuis un bon de commande (ses lignes « produit ») ou à la main,
  imprimables avec une zone de signature. La validation refuse une livraison sans stock suffisant ou
  avec un n° de série absent de l'entrepôt ; elle sort les articles du stock et attribue les n° de
  série au client (`/achats/stock/series/` dit où est chaque pièce).
- **Bon de commande** : la fiche montre ses commandes fournisseurs et bons de livraison, et propose
  « Préparer la commande fournisseur » et « Préparer un bon de livraison ».

## Support

Écrans de l'équipe sous `/support/` ; portail client sur son propre nom d'hôte, `SUPPORT_HOTE_PORTAIL` (même application,
choisie selon le nom d'hôte). Un seul fichier clients : chaque ticket pointe vers la société
et le contact du CRM, les forfaits sont les contrats « Forfait d'heures prépayé ».

- **Tickets ASK-0001** : mail (relève IMAP, `support_relever_mails`), portail, téléphone, sur place. Types, catégories sur deux niveaux, priorités, statuts dont « en attente du client » et « en attente d'un tiers », étiquettes, tickets liés, fusion des doublons.
- **Mails** : accusé de réception, réponses envoyées au client avec ses pièces jointes, `[ASK-0001]` dans l'objet pour rattacher les réponses (ou `In-Reply-To`), historique cité retiré, réponses automatiques ignorées. Un message sur un ticket fermé ouvre un nouveau ticket lié.
- **SLA** (*Politiques SLA* dans l'admin) : première réponse et résolution par priorité, et par type de client si besoin ; heures ouvrées lun.–ven. 9 h–18 h hors jours fériés (`SUPPORT_HORAIRES`) ; le délai s'arrête pendant l'attente du client ou d'un tiers. Alerte par mail 2 h avant l'échéance.
- **Conversation** : réponses au client, notes internes, réponses types (variables `{prenom}`, `{client}`, `{ticket}`, `{sujet}`, `{portail}`), pièces jointes dans `<dossier client>/Espace client/Support/ASK-xxxx/` sur Nextcloud.
- **Temps passé** : au quart d'heure entamé à distance, une heure minimum sur place ; décompté du forfait prépayé en cours (valable un an, le plus ancien d'abord) ; frais de déplacement repris de la grille selon le site du ticket.
- **Automatisations** : règles à la création (si canal, type de client, mots, client → priorité, catégorie, type, étiquette, assignation), relance du client après 3 jours d'attente, résolution sans réponse 7 jours après, fermeture 5 jours après résolution (`support_automatismes`).
- **Base de connaissances** : articles publics ou internes, suggérés pendant la saisie d'une demande sur le portail, votes « utile ».
- **Rapports** : ouverts, retards, délais tenus, satisfaction, temps par client, forfaits à renouveler, catégories, canaux.
- **Portail** : demandes du contact (ou de toute sa société, case « voit tous les tickets »), nouvelle demande avec urgence, réponses et fichiers, « mon problème est réglé », avis en un clic, solde du forfait, aide.

Laissés de côté (faits pour des équipes) : changements et approbations, groupes d'agents, inventaire des équipements, chat en direct.

## Documentation clients (documentation permanente)

Sous `/documentation/` et depuis la fiche société (bouton et panneau « Documentation »). Le plan suit le modèle
LaTeX « Documentation permanente » (Philosophie, Documentation d'état, Procédures), créé au premier accès.

- **Rédaction** en Markdown réduit (`documentation/rendu.py`) avec aperçu ; `[[texte]]` marque une zone à compléter ;
  trames pour réseau, serveurs, imprimantes, APNs, comptes, procédures, PRA ; « Informations globales » se remplit
  depuis la fiche ; un chapitre par site supplémentaire.
- **Secrets** : jamais dans le CRM. Le texte cite `{{secret:cle}}`, la valeur vit dans 1Password (coffre « <code> - <nom> » du client,
  élément titré par la clé). Lecture à la demande par un serveur 1Password Connect (`documentation/onepassword.py`),
  chaque affichage ou copie inscrit au *Journal des accès*.
- **Génération** : `.tex` pour `zapram.cls` (niveau TLP, version finale, `\importpassword{cle}` à la place des secrets),
  aperçu expurgé, PDF compilé sur le serveur, dépôt du `.tex` dans Nextcloud, et script macOS qui met à jour une
  image disque chiffrée du client depuis 1Password, compile puis l'éjecte.

## Règles métier déjà codées

- **Client** : case Professionnel / Particulier, statut suspect → prospect → client → ancien, source, apporteur, responsable du compte.
- **Code client** `CUAAMM-XXXX` (compteur global, jamais réutilisé) et dossier Nextcloud `<NEXTCLOUD_RACINE_CLIENTS>/<code>/` remplis automatiquement.
- **Déplacement** (grille modifiable dans *Grille des déplacements*) : distance aller-retour depuis `DEPLACEMENT_DEPART` ; tranches et prix réglables (grille d'exemple : moins de 5 km gratuit, 5–20 km 15 €, 20–35 km 30 €, 35–50 km 50 €, au-delà sur devis) ; majoration montagne `DEPLACEMENT_MAJORATION_MONTAGNE`, puis + péage aller-retour. HT pour un professionnel, TTC pour un particulier.
- La distance, le péage et la case montagne se saisissent sur le site du client.
