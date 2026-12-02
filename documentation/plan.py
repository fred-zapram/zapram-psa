"""Plan de la « Documentation permanente » (modèle LaTeX du thème) et trames de départ.

Chaque entrée : (clé, partie, chapitre, section). Une section vide signifie que le
contenu se range directement sous le chapitre, comme dans le modèle .tex.
"""
PHILO, ETAT, PROC = "Philosophie", "Documentation d'état", "Procédures"

PLAN = [
    ("vision", PHILO, "Règles et objectifs IT", "Vision globale"),
    ("regles", PHILO, "Règles et objectifs IT", "Règles de documentation"),
    ("normes", PHILO, "Régulations et normes", ""),
    ("nommage", PHILO, "Règles et conventions de nommage applicables", ""),
    ("pssi", PHILO, "Politique de sécurité SI", ""),
    ("infos", PHILO, "Informations globales", ""),
    ("decisions", PHILO, "Journal des décisions", ""),
    ("m365", ETAT, "Services cloud", "Microsoft 365 / Google Workspace"),
    ("mdm", ETAT, "Services cloud", "Solution MDM"),
    ("abm", ETAT, "Services cloud", "Apple Business Manager"),
    ("apns", ETAT, "Services cloud", "Apple Push Notification Services"),
    ("reseau", ETAT, "Site principal", "Infrastructure réseau"),
    ("serveurs", ETAT, "Site principal", "Serveurs"),
    ("imprimantes", ETAT, "Site principal", "Imprimantes"),
    ("configs", ETAT, "Configurations standardisées", ""),
    ("gia", PROC, "Procédures opérationnelles", "Gestion des identités"),
    ("terminaux", PROC, "Procédures opérationnelles", "Gestion des terminaux"),
    ("apps", PROC, "Procédures opérationnelles", "Gestion des applications"),
    ("comptes", PROC, "Mémos", "Comptes de services"),
    ("pra", PROC, "Gestion des désastres", ""),
]
PARTIES = [PHILO, ETAT, PROC]

# Sections ajoutées pour chaque site supplémentaire du client
SECTIONS_SITE = [("reseau", "Infrastructure réseau"), ("serveurs", "Serveurs"), ("imprimantes", "Imprimantes")]

TRAMES = {
    "reseau": (
        "## Accès Internet\n\n| Élément | Valeur |\n|---|---|\n| Opérateur | [[opérateur]] |\n"
        "| Box / routeur | [[modèle]] |\n| IP publique | [[fixe ou dynamique]] |\n| Admin box | {{secret:box_admin}} |\n\n"
        "## Plan d'adressage\n\n| VLAN | Réseau | Usage |\n|---|---|---|\n| 1 | [[192.168.1.0/24]] | Bureautique |\n\n"
        "## Wi-Fi\n\n- SSID : [[nom]]\n- Clé : {{secret:wifi_bureau}}"),
    "serveurs": (
        "## [[Nom du serveur]]\n\n| Élément | Valeur |\n|---|---|\n| Modèle | [[modèle]] |\n| Adresse IP | [[ip]] |\n"
        "| Rôle | [[rôle]] |\n| Compte admin | {{secret:serveur_admin}} |\n\nSauvegarde : [[où, quand, rétention]]"),
    "imprimantes": "| Imprimante | Emplacement | IP | Pilote |\n|---|---|---|---|\n| [[modèle]] | [[pièce]] | [[ip]] | [[pilote]] |",
    "comptes": "| Compte | Usage | Secret |\n|---|---|---|\n| [[compte]] | [[usage]] | {{secret:nom_de_la_cle}} |",
    "apns": (
        "Le compte Apple (géré) ci-dessous est utilisé pour l'obtention des certificats APNs du MDM.\n\n"
        "| Élément | Valeur |\n|---|---|\n| Identifiant | [[apns@domaine-du-client.fr]] |\n"
        "| Mot de passe | {{secret:appleid_apns_pwd}} |"),
    "gia": (
        "## Arrivée d'un salarié\n\n1. Créer le compte [[annuaire]]\n2. Attribuer la licence\n3. Ajouter aux groupes\n\n"
        "## Départ d'un salarié\n\n1. Bloquer la connexion\n2. Transférer la boîte mail\n3. Retirer la licence"),
    "pra": (
        "## Scénarios\n\n| Incident | Impact | Reprise |\n|---|---|---|\n"
        "| Panne du poste principal | [[impact]] | [[procédure]] |\n"
        "| Rançongiciel | [[impact]] | Restauration depuis [[sauvegarde hors ligne]] |\n\n"
        "## Contacts d'urgence\n\n- [[nom, téléphone]]"),
}


def trame(cle):
    """La trame d'une section, y compris pour les sections d'un site supplémentaire (site2-reseau…)."""
    return TRAMES.get(cle.split("-", 1)[-1] if cle.startswith("site") else cle, "")
