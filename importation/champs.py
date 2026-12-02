"""Champs que l'import sait remplir, pour les clients et pour les articles.

Chaque champ cible porte ses synonymes : un en-tête de colonne qui correspond (accents, casse
et ponctuation ignorés) est proposé automatiquement à l'étape de mappage.
"""
import re
import unicodedata
from dataclasses import dataclass, field


def normaliser(texte):
    """« N° SIRET » → « n siret » : sans accents, en minuscules, ponctuation réduite à des espaces."""
    texte = unicodedata.normalize("NFKD", str(texte or "")).encode("ascii", "ignore").decode()
    return re.sub(r"[^a-z0-9]+", " ", texte.lower()).strip()


@dataclass(frozen=True)
class Cible:
    code: str
    libelle: str
    groupe: str
    obligatoire: bool = False
    synonymes: tuple = ()
    aide: str = ""
    exemples: tuple = field(default=("", ""))

    def noms(self):
        return {normaliser(n) for n in (self.code, self.libelle, *self.synonymes)}


CLIENTS = (
    Cible("nom", "Raison sociale ou nom", "Client", obligatoire=True,
          synonymes=("raison sociale", "societe", "entreprise", "client", "nom du client", "denomination",
                     "nom client", "company", "name", "nom de famille"),
          aide="Raison sociale pour un professionnel, nom de famille pour un particulier.",
          exemples=("Menuiserie Duval", "DURAND")),
    Cible("prenom", "Prénom (particulier)", "Client", synonymes=("prenom", "first name", "firstname"),
          aide="Ajouté après le nom pour un particulier : « DURAND Marie ».", exemples=("", "Marie")),
    Cible("categorie", "Type de client", "Client",
          synonymes=("type", "type client", "categorie", "forme", "segment", "typologie"),
          aide="TPE, PME, Association, Collectivité ou Particulier.", exemples=("TPE", "Particulier")),
    Cible("statut", "Statut", "Client", synonymes=("etat", "status", "cycle de vie"),
          aide="Suspect, Prospect, Client ou Ancien client. Vide : la valeur choisie au mappage.",
          exemples=("Client", "Prospect")),
    Cible("reference_externe", "Ancien numéro client", "Client",
          synonymes=("numero client", "n client", "code client", "ancien n", "ancien numero", "ancien code", "ref client", "reference client", "id client",
                     "identifiant", "id", "compte client", "numero de compte"),
          aide="Numéro dans l'ancien outil. Le PSA attribue toujours son propre code CUAAMM-XXXX.",
          exemples=("C00042", "C00043")),
    Cible("siren", "SIREN ou SIRET", "Client", synonymes=("siret", "n siren", "n siret", "numero siren",
                                                          "numero siret", "siren siret"),
          aide="9 chiffres (SIREN) ; un SIRET de 14 chiffres est réduit à son SIREN.",
          exemples=("123 456 789", "")),
    Cible("duns", "Numéro D-U-N-S", "Client", synonymes=("d u n s", "dun s", "dunsnumber", "numero duns"),
          exemples=("", "")),
    Cible("compte_apple", "N° de compte Apple (SAP)", "Client",
          synonymes=("compte apple", "apple sap", "sap", "numero apple", "apple customer number"),
          exemples=("", "")),
    Cible("secteur", "Secteur d'activité", "Client", synonymes=("secteur", "activite", "naf", "code naf", "ape",
                                                                "industrie", "metier"),
          exemples=("Menuiserie", "")),
    Cible("effectif", "Effectif", "Client", synonymes=("salaries", "nombre de salaries", "employes", "taille"),
          exemples=("8", "")),
    Cible("email", "E-mail principal", "Client",
          synonymes=("mail", "courriel", "adresse mail", "adresse email", "e mail", "email societe"),
          exemples=("contact@duval.fr", "marie.durand@exemple.fr")),
    Cible("telephone", "Téléphone", "Client", synonymes=("tel", "telephone standard", "phone", "standard",
                                                       "telephone fixe", "fixe"),
          exemples=("04 65 71 00 00", "06 00 00 00 00")),
    Cible("source", "Origine", "Client", synonymes=("source", "provenance", "canal", "origine du contact"),
          aide="Recommandation, Site web, Salon, LinkedIn, Appel entrant, Réseau ou Autre.",
          exemples=("Recommandation", "")),
    Cible("apporteur", "Apporteur", "Client", synonymes=("apporteur d affaires", "prescripteur", "recommande par"),
          exemples=("", "")),
    Cible("notes", "Notes", "Client", synonymes=("note", "commentaire", "commentaires", "remarque", "remarques",
                                                 "observations", "description"),
          exemples=("", "")),
    Cible("adresse", "Adresse", "Site principal", synonymes=("rue", "adresse 1", "adresse ligne 1", "voie",
                                                            "address", "street"),
          exemples=("12 rue des Artisans", "3 chemin des Prés")),
    Cible("code_postal", "Code postal", "Site principal", synonymes=("cp", "postal code", "zip", "code post"),
          exemples=("26000", "56000")),
    Cible("commune", "Commune", "Site principal", synonymes=("ville", "localite", "city", "town"),
          exemples=("Valence", "Vannes")),
    Cible("contact_prenom", "Prénom du contact", "Contact principal",
          synonymes=("prenom contact", "contact prenom", "prenom interlocuteur"), exemples=("Sophie", "")),
    Cible("contact_nom", "Nom du contact", "Contact principal",
          synonymes=("nom contact", "contact", "contact nom", "interlocuteur", "nom interlocuteur"),
          exemples=("Duval", "")),
    Cible("contact_role", "Rôle du contact", "Contact principal",
          synonymes=("fonction", "poste", "titre", "role", "fonction contact"), exemples=("Gérante", "")),
    Cible("contact_email", "E-mail du contact", "Contact principal",
          synonymes=("email contact", "mail contact", "courriel contact"), exemples=("sophie@duval.fr", "")),
    Cible("contact_telephone", "Téléphone du contact", "Contact principal",
          synonymes=("telephone contact", "tel contact", "ligne directe"), exemples=("", "")),
    Cible("contact_mobile", "Mobile du contact", "Contact principal",
          synonymes=("mobile", "portable", "gsm", "telephone portable", "tel portable", "cellulaire"),
          exemples=("06 12 34 56 78", "")),
)

ARTICLES = (
    Cible("libelle", "Libellé", "Article", obligatoire=True,
          synonymes=("designation", "nom", "intitule", "article", "produit", "description courte", "titre",
                     "nom du produit", "product name", "name"),
          exemples=("MacBook Air 13 M4 16 Go 512 Go", "Assistance à distance")),
    Cible("type", "Type", "Article", synonymes=("type article", "nature", "categorie", "famille"),
          aide="Produit ou Service (matériel, licence → produit ; prestation, main d'œuvre → service). "
               "Vide : la valeur choisie au mappage.",
          exemples=("Produit", "Service")),
    Cible("reference", "Référence interne", "Article",
          synonymes=("ref", "ref interne", "code article", "code", "sku", "reference article", "code produit"),
          aide="Vide : attribuée automatiquement (ART-00001).", exemples=("MBA13-M4", "ASSIST-DIST")),
    Cible("description", "Description", "Article", synonymes=("description longue", "detail", "details",
                                                              "descriptif"),
          exemples=("", "Intervention à distance, décompte au quart d'heure")),
    Cible("marque", "Marque", "Article", synonymes=("fabricant", "constructeur", "editeur", "brand",
                                                    "manufacturer"),
          exemples=("Apple", "")),
    Cible("reference_fabricant", "Référence fabricant", "Article",
          synonymes=("ref fabricant", "reference constructeur", "part number", "pn", "mpn", "ref constructeur",
                     "vpn", "manufacturer part number"),
          exemples=("MW123FN/A", "")),
    Cible("ean", "Code EAN", "Article", synonymes=("ean13", "gtin", "code barre", "upc"),
          exemples=("0195949000000", "")),
    Cible("fournisseur", "Fournisseur", "Article", synonymes=("distributeur", "grossiste", "supplier", "vendor"),
          exemples=("TD SYNNEX", "")),
    Cible("prix_achat_ht", "Prix d'achat HT", "Prix",
          synonymes=("prix achat", "achat ht", "pa ht", "cout", "cout ht", "prix revient", "prix d achat",
                     "cost", "prix net", "prix fournisseur"),
          exemples=("1 149,00", "")),
    Cible("prix_vente_ht", "Prix de vente HT", "Prix",
          synonymes=("prix", "prix ht", "pv ht", "prix vente", "prix unitaire", "prix unitaire ht", "tarif",
                     "tarif ht", "price", "pu ht"),
          exemples=("1 399,00", "60,00")),
    Cible("prix_vente_ttc", "Prix de vente TTC", "Prix",
          synonymes=("prix ttc", "pv ttc", "tarif ttc", "prix public", "prix public ttc"),
          aide="Converti en HT avec le taux de TVA si le prix HT est absent.", exemples=("", "")),
    Cible("taux_tva", "Taux de TVA (%)", "Prix", synonymes=("tva", "taux tva", "tva %", "vat"),
          aide="20 par défaut. « 20 », « 20 % » ou « 0,2 ».", exemples=("20", "20")),
    Cible("unite", "Unité", "Prix", synonymes=("unite de vente", "conditionnement", "uv", "unit"),
          aide="Pièce, heure, jour, forfait, mois, an, poste / mois, utilisateur / mois.",
          exemples=("pièce", "heure")),
    Cible("recurrent", "Récurrent", "Prix", synonymes=("abonnement", "recurrence", "mensuel"),
          aide="Oui ou non.", exemples=("non", "non")),
    Cible("actif", "Actif", "Prix", synonymes=("en vente", "disponible", "statut", "etat"),
          aide="Oui ou non. Vide : actif.", exemples=("oui", "oui")),
)

TYPES = {
    "clients": {"nom": "Clients", "cibles": CLIENTS, "fichier": "modele-import-clients.csv",
                "texte": "Fiches clients, avec leur site principal et un contact."},
    "articles": {"nom": "Articles", "cibles": ARTICLES, "fichier": "modele-import-articles.csv",
                 "texte": "Produits et services du catalogue, avec leurs prix."},
}


def cibles(type_):
    return TYPES[type_]["cibles"]


def par_code(type_):
    return {c.code: c for c in cibles(type_)}
