"""Champs que l'import sait remplir, pour les clients et pour les articles.

Chaque champ cible porte ses synonymes : un en-tête de colonne qui correspond (accents, casse
et ponctuation ignorés) est proposé automatiquement à l'étape de mappage.
"""
import re
import unicodedata
from dataclasses import dataclass, field

from django.utils.translation import gettext_lazy as _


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
    Cible("nom", _("Raison sociale ou nom"), _("Client"), obligatoire=True,
          synonymes=("raison sociale", "societe", "entreprise", "client", "nom du client", "denomination",
                     "nom client", "company", "name", "nom de famille"),
          aide=_("Raison sociale pour un professionnel, nom de famille pour un particulier."),
          exemples=("Menuiserie Duval", "DURAND")),
    Cible("prenom", _("Prénom (particulier)"), _("Client"), synonymes=("prenom", "first name", "firstname"),
          aide=_("Ajouté après le nom pour un particulier : « DURAND Marie »."), exemples=("", "Marie")),
    Cible("categorie", _("Type de client"), _("Client"),
          synonymes=("type", "type client", "categorie", "forme", "segment", "typologie"),
          aide=_("TPE, PME, Association, Collectivité ou Particulier."), exemples=("TPE", "Particulier")),
    Cible("statut", _("Statut"), _("Client"), synonymes=("etat", "status", "cycle de vie"),
          aide=_("Suspect, Prospect, Client ou Ancien client. Vide : la valeur choisie au mappage."),
          exemples=("Client", "Prospect")),
    Cible("reference_externe", _("Ancien numéro client"), _("Client"),
          synonymes=("numero client", "n client", "code client", "ancien n", "ancien numero", "ancien code", "ref client", "reference client", "id client",
                     "identifiant", "id", "compte client", "numero de compte"),
          aide=_("Numéro dans l'ancien outil. Le PSA attribue toujours son propre code CUAAMM-XXXX."),
          exemples=("C00042", "C00043")),
    Cible("siren", _("SIREN ou SIRET"), _("Client"), synonymes=("siret", "n siren", "n siret", "numero siren",
                                                          "numero siret", "siren siret"),
          aide=_("9 chiffres (SIREN) ; un SIRET de 14 chiffres est réduit à son SIREN."),
          exemples=("123 456 789", "")),
    Cible("duns", _("Numéro D-U-N-S"), _("Client"), synonymes=("d u n s", "dun s", "dunsnumber", "numero duns"),
          exemples=("", "")),
    Cible("compte_apple", _("N° de compte Apple (SAP)"), _("Client"),
          synonymes=("compte apple", "apple sap", "sap", "numero apple", "apple customer number"),
          exemples=("", "")),
    Cible("secteur", _("Secteur d'activité"), _("Client"), synonymes=("secteur", "activite", "naf", "code naf", "ape",
                                                                "industrie", "metier"),
          exemples=("Menuiserie", "")),
    Cible("effectif", _("Effectif"), _("Client"), synonymes=("salaries", "nombre de salaries", "employes", "taille"),
          exemples=("8", "")),
    Cible("email", _("E-mail principal"), _("Client"),
          synonymes=("mail", "courriel", "adresse mail", "adresse email", "e mail", "email societe"),
          exemples=("contact@duval.fr", "marie.durand@exemple.fr")),
    Cible("telephone", _("Téléphone"), _("Client"), synonymes=("tel", "telephone standard", "phone", "standard",
                                                       "telephone fixe", "fixe"),
          exemples=("04 65 71 00 00", "06 00 00 00 00")),
    Cible("source", _("Origine"), _("Client"), synonymes=("source", "provenance", "canal", "origine du contact"),
          aide=_("Recommandation, Site web, Salon, LinkedIn, Appel entrant, Réseau ou Autre."),
          exemples=("Recommandation", "")),
    Cible("apporteur", _("Apporteur"), _("Client"), synonymes=("apporteur d affaires", "prescripteur", "recommande par"),
          exemples=("", "")),
    Cible("notes", _("Notes"), _("Client"), synonymes=("note", "commentaire", "commentaires", "remarque", "remarques",
                                                 "observations", "description"),
          exemples=("", "")),
    Cible("adresse", _("Adresse"), _("Site principal"), synonymes=("rue", "adresse 1", "adresse ligne 1", "voie",
                                                            "address", "street"),
          exemples=("12 rue des Artisans", "3 chemin des Prés")),
    Cible("code_postal", _("Code postal"), _("Site principal"), synonymes=("cp", "postal code", "zip", "code post"),
          exemples=("26000", "56000")),
    Cible("commune", _("Commune"), _("Site principal"), synonymes=("ville", "localite", "city", "town"),
          exemples=("Valence", "Vannes")),
    Cible("contact_prenom", _("Prénom du contact"), _("Contact principal"),
          synonymes=("prenom contact", "contact prenom", "prenom interlocuteur"), exemples=("Sophie", "")),
    Cible("contact_nom", _("Nom du contact"), _("Contact principal"),
          synonymes=("nom contact", "contact", "contact nom", "interlocuteur", "nom interlocuteur"),
          exemples=("Duval", "")),
    Cible("contact_role", _("Rôle du contact"), _("Contact principal"),
          synonymes=("fonction", "poste", "titre", "role", "fonction contact"), exemples=("Gérante", "")),
    Cible("contact_email", _("E-mail du contact"), _("Contact principal"),
          synonymes=("email contact", "mail contact", "courriel contact"), exemples=("sophie@duval.fr", "")),
    Cible("contact_telephone", _("Téléphone du contact"), _("Contact principal"),
          synonymes=("telephone contact", "tel contact", "ligne directe"), exemples=("", "")),
    Cible("contact_mobile", _("Mobile du contact"), _("Contact principal"),
          synonymes=("mobile", "portable", "gsm", "telephone portable", "tel portable", "cellulaire"),
          exemples=("06 12 34 56 78", "")),
)

ARTICLES = (
    Cible("libelle", _("Libellé"), _("Article"), obligatoire=True,
          synonymes=("designation", "nom", "intitule", "article", "produit", "description courte", "titre",
                     "nom du produit", "product name", "name"),
          exemples=("MacBook Air 13 M4 16 Go 512 Go", "Assistance à distance")),
    Cible("type", _("Type"), _("Article"), synonymes=("type article", "nature", "categorie", "famille"),
          aide=_("Produit ou Service (matériel, licence → produit ; prestation, main d'œuvre → service). "
               "Vide : la valeur choisie au mappage."),
          exemples=("Produit", "Service")),
    Cible("reference", _("Référence interne"), _("Article"),
          synonymes=("ref", "ref interne", "code article", "code", "sku", "reference article", "code produit"),
          aide=_("Vide : attribuée automatiquement (ART-00001)."), exemples=("MBA13-M4", "ASSIST-DIST")),
    Cible("description", _("Description"), _("Article"), synonymes=("description longue", "detail", "details",
                                                              "descriptif"),
          exemples=("", "Intervention à distance, décompte au quart d'heure")),
    Cible("marque", _("Marque"), _("Article"), synonymes=("fabricant", "constructeur", "editeur", "brand",
                                                    "manufacturer"),
          exemples=("Apple", "")),
    Cible("reference_fabricant", _("Référence fabricant"), _("Article"),
          synonymes=("ref fabricant", "reference constructeur", "part number", "pn", "mpn", "ref constructeur",
                     "vpn", "manufacturer part number"),
          exemples=("MW123FN/A", "")),
    Cible("ean", _("Code EAN"), _("Article"), synonymes=("ean13", "gtin", "code barre", "upc"),
          exemples=("0195949000000", "")),
    Cible("fournisseur", _("Fournisseur"), _("Article"), synonymes=("distributeur", "grossiste", "supplier", "vendor"),
          exemples=("TD SYNNEX", "")),
    Cible("prix_achat_ht", _("Prix d'achat HT"), _("Prix"),
          synonymes=("prix achat", "achat ht", "pa ht", "cout", "cout ht", "prix revient", "prix d achat",
                     "cost", "prix net", "prix fournisseur"),
          exemples=("1 149,00", "")),
    Cible("prix_vente_ht", _("Prix de vente HT"), _("Prix"),
          synonymes=("prix", "prix ht", "pv ht", "prix vente", "prix unitaire", "prix unitaire ht", "tarif",
                     "tarif ht", "price", "pu ht"),
          exemples=("1 399,00", "60,00")),
    Cible("prix_vente_ttc", _("Prix de vente TTC"), _("Prix"),
          synonymes=("prix ttc", "pv ttc", "tarif ttc", "prix public", "prix public ttc"),
          aide=_("Converti en HT avec le taux de TVA si le prix HT est absent."), exemples=("", "")),
    Cible("taux_tva", _("Taux de TVA (%)"), _("Prix"), synonymes=("tva", "taux tva", "tva %", "vat"),
          aide=_("20 par défaut. « 20 », « 20 % » ou « 0,2 »."), exemples=("20", "20")),
    Cible("unite", _("Unité"), _("Prix"), synonymes=("unite de vente", "conditionnement", "uv", "unit"),
          aide=_("Pièce, heure, jour, forfait, mois, an, poste / mois, utilisateur / mois."),
          exemples=("pièce", "heure")),
    Cible("recurrent", _("Récurrent"), _("Prix"), synonymes=("abonnement", "recurrence", "mensuel"),
          aide=_("Oui ou non."), exemples=("non", "non")),
    Cible("actif", _("Actif"), _("Prix"), synonymes=("en vente", "disponible", "statut", "etat"),
          aide=_("Oui ou non. Vide : actif."), exemples=("oui", "oui")),
)

TYPES = {
    "clients": {"nom": _("Clients"), "cibles": CLIENTS, "fichier": "modele-import-clients.csv",
                "texte": _("Fiches clients, avec leur site principal et un contact.")},
    "articles": {"nom": _("Articles"), "cibles": ARTICLES, "fichier": "modele-import-articles.csv",
                 "texte": _("Produits et services du catalogue, avec leurs prix.")},
}


def cibles(type_):
    return TYPES[type_]["cibles"]


def par_code(type_):
    return {c.code: c for c in cibles(type_)}
