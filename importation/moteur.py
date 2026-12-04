"""Lecture des CSV, proposition de mappage, analyse ligne à ligne et écriture en base.

L'analyse ne touche à rien : elle sert à l'aperçu et est refaite à l'identique au moment
d'écrire, pour que ce qui s'importe soit exactement ce qui a été montré.
"""
import csv
import io
import re
from dataclasses import dataclass, field
from decimal import Decimal, InvalidOperation, ROUND_HALF_UP

from django.core.exceptions import ValidationError
from django.core.validators import validate_email
from django.db import transaction
from django.utils import timezone

from catalogue.models import Article
from clients.models import Client, Contact, Site

from .champs import TYPES, cibles, normaliser, par_code
from .models import Correspondance, Importation
from django.utils.translation import gettext as _

TAILLE_MAX = 5 * 1024 * 1024
LIGNES_MAX = 5000
SEPARATEURS = (";", ",", "\t", "|")


class FichierIllisible(Exception):
    pass


# --- Lecture -----------------------------------------------------------------

def lire_csv(contenu):
    """Octets d'un CSV → (entêtes, [[n° de ligne, valeurs]], séparateur, encodage)."""
    if len(contenu) > TAILLE_MAX:
        raise FichierIllisible(_("Le fichier dépasse 5 Mo. Découpez-le en plusieurs imports."))
    for encodage in ("utf-8-sig", "cp1252"):
        try:
            texte = contenu.decode(encodage)
            break
        except UnicodeDecodeError:
            continue
    else:
        raise FichierIllisible(_("Encodage du fichier non reconnu. Enregistrez-le en CSV UTF-8."))
    texte = texte.replace("\r\n", "\n").replace("\r", "\n")
    debut = 0
    if texte[:4].lower() == "sep=":  # première ligne « sep=; » ajoutée par Excel
        separateur = texte[4:5] or ";"
        debut = texte.find("\n") + 1
    else:
        premiere = texte.split("\n", 1)[0]
        separateur = max(SEPARATEURS, key=premiere.count)
        if not premiere.count(separateur):
            separateur = ";"
    lecteur = csv.reader(io.StringIO(texte[debut:]), delimiter=separateur)
    try:
        rangs = list(lecteur)
    except csv.Error as e:
        raise FichierIllisible((_("CSV mal formé : %(e)s.") % {"e": e}))
    numero_entete = 1 + (1 if debut else 0)
    while rangs and not any(c.strip() for c in rangs[0]):
        rangs.pop(0)
        numero_entete += 1
    if not rangs:
        raise FichierIllisible(_("Le fichier est vide."))
    entetes = [c.strip() or f"Colonne {i + 1}" for i, c in enumerate(rangs[0])]
    lignes = []
    for i, rang in enumerate(rangs[1:]):
        if not any(c.strip() for c in rang):
            continue
        valeurs = [c.strip() for c in rang[:len(entetes)]]
        valeurs += [""] * (len(entetes) - len(valeurs))
        lignes.append([numero_entete + i + 1, valeurs])
    if not lignes:
        raise FichierIllisible(_("Le fichier ne contient que la ligne d'en-têtes."))
    if len(lignes) > LIGNES_MAX:
        raise FichierIllisible((_("%(len)s lignes : l'import se limite à %(LIGNES_MAX)s lignes par fichier.") % {"len": len(lignes), "LIGNES_MAX": LIGNES_MAX}))
    return entetes, lignes, separateur, encodage.replace("-sig", "")


# --- Mappage -----------------------------------------------------------------

def proposer(type_, entetes):
    """{indice: (code du champ ou "", "memoire" | "nom" | "")} pour chaque colonne."""
    memoire = dict(Correspondance.objects.filter(type=type_).values_list("entete", "champ"))
    index = {}
    for c in cibles(type_):
        for n in c.noms():
            index.setdefault(n, c.code)
    codes = par_code(type_)
    pris, propositions = set(), {}
    for i, entete in enumerate(entetes):
        n = normaliser(entete)
        if n in memoire:
            champ, origine = memoire[n], "memoire"
        else:
            champ, origine = index.get(n, ""), "nom"
        if not champ or champ not in codes or champ in pris:
            champ, origine = "", ("memoire" if n in memoire and not memoire[n] else "")
        pris.add(champ)
        propositions[str(i)] = (champ, origine)
    return propositions


def verifier_mappage(type_, correspondances):
    """Liste des problèmes : champ obligatoire absent, champ choisi deux fois."""
    problemes, vus = [], {}
    codes = par_code(type_)
    for i, champ in correspondances.items():
        if champ and champ in vus:
            problemes.append((_("« %(libelle)s » est choisi pour deux colonnes.") % {"libelle": codes[champ].libelle}))
        vus[champ] = i
    for c in cibles(type_):
        if c.obligatoire and c.code not in vus:
            problemes.append((_("Choisissez la colonne qui donne « %(libelle)s » (obligatoire).") % {"libelle": c.libelle}))
    return problemes


def memoriser(imp):
    for i, entete in enumerate(imp.entetes):
        n = normaliser(entete)
        if n:
            Correspondance.objects.update_or_create(
                type=imp.type, entete=n[:200], defaults={"champ": imp.correspondances.get(str(i), "")})


# --- Conversions ---------------------------------------------------------------

def _decimal(texte):
    t = re.sub(r"[\s  €]|eur", "", texte.lower())
    if "," in t and "." in t:
        t = t.replace(".", "").replace(",", ".") if t.rfind(",") > t.rfind(".") else t.replace(",", "")
    else:
        t = t.replace(",", ".")
    try:
        d = Decimal(t)
    except InvalidOperation:
        raise ValueError
    if d < 0 or not d.is_finite():
        raise ValueError
    return d.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)


OUI = {"oui", "o", "yes", "y", "1", "vrai", "true", "x", "actif", "active"}
NON = {"non", "n", "no", "0", "faux", "false", "inactif", "inactive"}


def _booleen(texte):
    n = normaliser(texte)
    if n in OUI:
        return True
    if n in NON:
        return False
    raise ValueError


def _choix(texte, table):
    n = normaliser(texte)
    if n in table:
        return table[n]
    for cle in sorted(table, key=len, reverse=True):  # « ancien client 2019 » → ancien
        if len(cle) > 2 and n.startswith(cle + " "):
            return table[cle]
    raise ValueError


CATEGORIES = {
    "tpe": "tpe", "tres petite entreprise": "tpe", "micro entreprise": "tpe", "auto entrepreneur": "tpe",
    "pme": "pme", "petite et moyenne entreprise": "pme", "eti": "pme",
    "association": "association", "asso": "association",
    "collectivite": "collectivite", "mairie": "collectivite", "commune": "collectivite",
    "administration": "collectivite", "etablissement public": "collectivite",
    "particulier": "particulier", "part": "particulier", "perso": "particulier", "personnel": "particulier",
    "individuel": "particulier", "prive": "particulier",
    "professionnel": "", "pro": "", "entreprise": "", "societe": "",
}
STATUTS = {"suspect": "suspect", "prospect": "prospect", "client": "client", "actif": "client",
           "ancien": "ancien", "ancien client": "ancien", "inactif": "ancien", "perdu": "ancien",
           "ferme": "ancien", "fermee": "ancien"}
SOURCES = {normaliser(v): k for k, v in Client.Source.choices} | {k: k for k in Client.Source.values} | {
    "salon": "salon", "site": "site", "web": "site", "bouche a oreille": "recommandation",
    "reseau": "reseau", "apporteur": "reseau", "appel": "appel", "telephone": "appel"}
TYPES_ARTICLE = {"produit": "produit", "materiel": "produit", "licence": "produit", "logiciel": "produit",
                 "fourniture": "produit", "marchandise": "produit", "consommable": "produit",
                 "service": "service", "prestation": "service", "main d oeuvre": "service",
                 "main d œuvre": "service", "abonnement": "service", "forfait": "service",
                 "intervention": "service", "mo": "service"}
UNITES = {normaliser(v): k for k, v in Article.Unite.choices} | {k: k for k in Article.Unite.values} | {
    "u": "piece", "un": "piece", "unite": "piece", "pce": "piece", "pc": "piece", "pieces": "piece",
    "h": "heure", "heures": "heure", "hr": "heure", "j": "jour", "jours": "jour", "forfaitaire": "forfait",
    "mensuel": "mois", "par mois": "mois", "annuel": "an", "annee": "an", "par an": "an",
    "poste": "poste_mois", "par poste": "poste_mois", "utilisateur": "utilisateur_mois",
    "par utilisateur": "utilisateur_mois", "licence": "piece"}


@dataclass
class Ligne:
    numero: int
    brut: list
    valeurs: dict = field(default_factory=dict)
    erreurs: list = field(default_factory=list)
    avertissements: list = field(default_factory=list)
    action: str = "creer"  # creer, completer, maj, ignorer, erreur
    existant: object = None
    motif: str = ""

    @property
    def titre(self):
        v = self.valeurs
        if "libelle" in v:
            return v["libelle"]
        if v.get("categorie") == "particulier" and v.get("prenom"):
            return f"{v.get('nom', '')} {v['prenom']}".strip()
        return v.get("nom", "")

    @property
    def sous_titre(self):
        v = self.valeurs
        morceaux = [v.get(k) for k in ("reference", "marque", "commune", "siren", "email") if v.get(k)]
        return " · ".join(str(m) for m in morceaux[:3])


def _texte(ligne, modele, code, valeur):
    try:
        longueur = modele._meta.get_field(code).max_length
    except Exception:
        longueur = None
    if longueur and len(valeur) > longueur:
        ligne.avertissements.append((_("%(champ)s tronqué à %(longueur)s caractères") % {"champ": code.replace('_', ' '), "longueur": longueur}))
        valeur = valeur[:longueur]
    return valeur


# --- Analyse : clients ---------------------------------------------------------

CHAMPS_CONTACT = {"contact_prenom": "prenom", "contact_nom": "nom", "contact_role": "role",
                  "contact_email": "email", "contact_telephone": "telephone", "contact_mobile": "mobile"}
CHAMPS_SITE = ("adresse", "code_postal", "commune")


def _convertir_client(ligne, brut_par_champ, defaut_statut):
    v = ligne.valeurs
    for code, texte in brut_par_champ.items():
        if not texte:
            continue
        try:
            if code == "categorie":
                v[code] = _choix(texte, CATEGORIES)
            elif code == "statut":
                v[code] = _choix(texte, STATUTS)
            elif code == "source":
                v[code] = _choix(texte, SOURCES)
            elif code == "siren":
                chiffres = re.sub(r"\D", "", texte)
                if len(chiffres) == 14:
                    chiffres = chiffres[:9]
                if len(chiffres) != 9:
                    ligne.erreurs.append((_("SIREN « %(texte)s » : 9 chiffres attendus (ou un SIRET de 14)") % {"texte": texte}))
                    continue
                v[code] = chiffres
            elif code == "duns":
                chiffres = re.sub(r"\D", "", texte)
                if len(chiffres) != 9:
                    ligne.avertissements.append((_("D-U-N-S « %(texte)s » ignoré : 9 chiffres attendus") % {"texte": texte}))
                    continue
                v[code] = chiffres
            elif code == "effectif":
                m = re.search(r"\d+", texte.replace(" ", ""))
                if not m:
                    raise ValueError
                v[code] = int(m.group())
            elif code in ("email", "contact_email"):
                try:
                    validate_email(texte)
                except ValidationError:
                    ligne.avertissements.append((_("e-mail « %(texte)s » ignoré : adresse invalide") % {"texte": texte}))
                    continue
                v[code] = texte.lower()
            elif code in CHAMPS_CONTACT:
                v[code] = _texte(ligne, Contact, CHAMPS_CONTACT[code], texte)
            elif code in CHAMPS_SITE:
                v[code] = _texte(ligne, Site, code, texte)
            elif code == "prenom":
                v[code] = texte
            else:
                v[code] = _texte(ligne, Client, code, texte)
        except ValueError:
            cible = par_code("clients")[code]
            message = (_("%(libelle)s « %(texte)s » non reconnu") % {"libelle": cible.libelle, "texte": texte})
            if code in ("categorie", "statut"):
                ligne.erreurs.append(f"{message} ({cible.aide.split('.')[0]})")
            else:
                ligne.avertissements.append((_("%(message)s, ignoré") % {"message": message}))
    if not v.get("nom"):
        ligne.erreurs.append(_("Raison sociale ou nom vide"))
    v.setdefault("statut", defaut_statut)
    if v.get("categorie") == "particulier" and v.get("prenom"):
        v["nom"] = _texte(ligne, Client, "nom", f"{v['nom'].upper()} {v['prenom']}")
    elif v.get("prenom") and v.get("nom"):
        ligne.avertissements.append(_("prénom ignoré : le client n'est pas un particulier"))
    if v.get("categorie") == "particulier" and v.get("siren"):
        ligne.erreurs.append(_("Un particulier n'a pas de SIREN"))


def _index_clients():
    index = {"ref": {}, "siren": {}, "email": {}, "nom": {}}
    for c in Client.objects.only("pk", "nom", "siren", "email", "reference_externe", "code_client"):
        if c.reference_externe:
            index["ref"].setdefault(normaliser(c.reference_externe), c)
        if c.siren:
            index["siren"].setdefault(c.siren, c)
        if c.email:
            index["email"].setdefault(c.email.lower(), c)
        index["nom"].setdefault(normaliser(c.nom), c)
    return index


def _cles_client(v):
    return [("ref", _("ancien numéro"), normaliser(v.get("reference_externe", ""))),
            ("siren", "SIREN", v.get("siren", "")),
            ("email", "e-mail", v.get("email", "")),
            ("nom", "nom", normaliser(v.get("nom", "")))]


def _cles_article(v):
    fabricant = normaliser(v.get("reference_fabricant", ""))
    return [("ref", "référence", normaliser(v.get("reference", ""))),
            ("fabricant", _("référence fabricant"), fabricant),
            ("ean", "EAN", v.get("ean", "")),
            ("libelle", "libellé", normaliser(v.get("libelle", "")))]


# --- Analyse : articles --------------------------------------------------------

def _convertir_article(ligne, brut_par_champ, defaut_type):
    v = ligne.valeurs
    for code, texte in brut_par_champ.items():
        if not texte:
            continue
        try:
            if code == "type":
                v[code] = _choix(texte, TYPES_ARTICLE)
            elif code == "unite":
                v[code] = _choix(texte, UNITES)
            elif code in ("prix_achat_ht", "prix_vente_ht", "prix_vente_ttc"):
                v[code] = _decimal(texte)
            elif code == "taux_tva":
                d = _decimal(texte.replace("%", ""))
                if d < 1 and d > 0:
                    d = (d * 100).quantize(Decimal("0.01"))
                if d > 100:
                    raise ValueError
                v[code] = d
            elif code in ("recurrent", "actif"):
                v[code] = _booleen(texte)
            elif code == "ean":
                chiffres = re.sub(r"\D", "", texte)
                if len(chiffres) not in (8, 12, 13, 14):
                    ligne.avertissements.append((_("EAN « %(texte)s » ignoré : 8, 12, 13 ou 14 chiffres attendus") % {"texte": texte}))
                    continue
                v[code] = chiffres
            elif code == "reference":
                v[code] = _texte(ligne, Article, code, texte.upper() if texte.upper().startswith("ART-") else texte)
            else:
                v[code] = _texte(ligne, Article, code, texte)
        except ValueError:
            cible = par_code("articles")[code]
            message = (_("%(libelle)s « %(texte)s » non reconnu") % {"libelle": cible.libelle, "texte": texte})
            if code in ("type", "prix_vente_ht", "prix_achat_ht", "prix_vente_ttc", "taux_tva"):
                ligne.erreurs.append(message)
            else:
                ligne.avertissements.append((_("%(message)s, ignoré") % {"message": message}))
    if not v.get("libelle"):
        ligne.erreurs.append(_("Libellé vide"))
    v.setdefault("type", defaut_type)
    ttc = v.pop("prix_vente_ttc", None)
    if ttc is not None and v.get("prix_vente_ht") is None:
        tva = v.get("taux_tva", Decimal("20"))
        v["prix_vente_ht"] = (ttc / (1 + tva / 100)).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)


def _index_articles():
    index = {"ref": {}, "fabricant": {}, "ean": {}, "libelle": {}}
    for a in Article.objects.only("pk", "reference", "reference_fabricant", "ean", "libelle"):
        if a.reference:
            index["ref"].setdefault(normaliser(a.reference), a)
        if a.reference_fabricant:
            index["fabricant"].setdefault(normaliser(a.reference_fabricant), a)
        if a.ean:
            index["ean"].setdefault(a.ean, a)
        index["libelle"].setdefault(normaliser(a.libelle), a)
    return index


# --- Analyse commune -------------------------------------------------------------

def analyser(imp):
    """Toutes les lignes du fichier, converties et classées (créer, compléter, ignorer, erreur)."""
    clients = imp.type == Importation.Type.CLIENTS
    index = _index_clients() if clients else _index_articles()
    cles = _cles_client if clients else _cles_article
    convertir = _convertir_client if clients else _convertir_article
    defaut = imp.valeur_defaut or ("client" if clients else "produit")
    colonnes = {int(i): champ for i, champ in imp.correspondances.items() if champ}
    vus_fichier = {k: {} for k in index}
    resultat = []
    for numero, valeurs in imp.lignes:
        ligne = Ligne(numero, valeurs)
        convertir(ligne, {champ: valeurs[i] for i, champ in colonnes.items() if i < len(valeurs)}, defaut)
        if ligne.erreurs:
            ligne.action = "erreur"
            resultat.append(ligne)
            continue
        for categorie, libelle, cle in cles(ligne.valeurs):
            if not cle:
                continue
            if cle in vus_fichier[categorie]:
                ligne.action, ligne.motif = "ignorer", (
                    (_("même %(libelle)s que la ligne %(valeur)s du fichier") % {"libelle": libelle, "valeur": vus_fichier[categorie][cle]}))
                break
            if cle in index[categorie]:
                ligne.existant = index[categorie][cle]
                ligne.motif = (_("même %(libelle)s que %(nom_existant)s") % {"libelle": libelle, "nom_existant": _nom_existant(ligne.existant)})
                ligne.action = {"ignorer": "ignorer", "completer": "completer", "maj": "maj"}[imp.doublons]
                break
        if ligne.action != "ignorer" or ligne.existant is not None:
            for categorie, _x, cle in cles(ligne.valeurs):
                if cle:
                    vus_fichier[categorie].setdefault(cle, numero)
        resultat.append(ligne)
    return resultat


def _nom_existant(obj):
    if isinstance(obj, Client):
        return f"{obj.code_client} {obj.nom}"
    return f"{obj.reference} {obj.libelle}"


def compter(lignes):
    total = {"creer": 0, "completer": 0, "maj": 0, "ignorer": 0, "erreur": 0}
    for ligne in lignes:
        total[ligne.action] += 1
    total["avertissements"] = sum(1 for ligne in lignes if ligne.avertissements and ligne.action != "erreur")
    return total


# --- Écriture ----------------------------------------------------------------------

def _affecter(obj, valeurs, mode):
    """Copie les valeurs ; « completer » ne remplit que les champs vides."""
    modifie = False
    for code, valeur in valeurs.items():
        if valeur in ("", None):
            continue
        actuel = getattr(obj, code)
        if mode == "completer" and actuel not in ("", None):
            continue
        if actuel != valeur:
            setattr(obj, code, valeur)
            modifie = True
    return modifie


CHAMPS_CLIENT = ("nom", "categorie", "statut", "reference_externe", "siren", "duns", "compte_apple", "secteur",
                 "effectif", "email", "telephone", "source", "apporteur", "notes")


def _ecrire_client(ligne, user):
    v = ligne.valeurs
    valeurs = {k: v[k] for k in CHAMPS_CLIENT if k in v}
    if ligne.existant is None:
        client = Client(responsable=user, **valeurs)
    else:
        client = Client.objects.get(pk=ligne.existant.pk)
        # Les notes de l'import s'ajoutent à celles de la fiche, sans les écraser.
        if valeurs.get("notes") and client.notes:
            valeurs["notes"] = (client.notes if valeurs["notes"] in client.notes
                                else f"{client.notes}\n\n{valeurs['notes']}")
            if ligne.action == "completer":
                client.notes = valeurs.pop("notes")
        _affecter(client, valeurs, ligne.action)
    client.clean()
    client.save()
    site_v = {k: v[k] for k in CHAMPS_SITE if v.get(k)}
    if site_v:
        site = client.sites.first()
        if site is None:
            Site.objects.create(client=client, nom="Siège" if client.siren else "Principal", **site_v)
        elif _affecter(site, site_v, "completer" if ligne.action == "completer" else "maj"):
            site.save()
    contact_v = {CHAMPS_CONTACT[k]: v[k] for k in CHAMPS_CONTACT if v.get(k)}
    if contact_v.get("nom") or contact_v.get("prenom"):
        contact_v.setdefault("nom", "")
        if not contact_v["nom"]:
            contact_v["nom"], contact_v["prenom"] = contact_v["prenom"], ""
        existant = None
        if ligne.existant is not None:
            for c in client.contacts.all():
                if (contact_v.get("email") and c.email.lower() == contact_v["email"]) or (
                        normaliser(c.nom) == normaliser(contact_v["nom"])
                        and normaliser(c.prenom) == normaliser(contact_v.get("prenom", ""))):
                    existant = c
                    break
        if existant is None:
            contact = Contact.objects.create(**contact_v)
            contact.clients.add(client)
        elif _affecter(existant, contact_v, "completer" if ligne.action == "completer" else "maj"):
            existant.save()
    return client


CHAMPS_ARTICLE = ("type", "reference", "libelle", "description", "marque", "reference_fabricant", "ean",
                  "fournisseur", "prix_achat_ht", "prix_vente_ht", "taux_tva", "unite", "recurrent", "actif")


def _ecrire_article(ligne, user):
    valeurs = {k: ligne.valeurs[k] for k in CHAMPS_ARTICLE if k in ligne.valeurs}
    if ligne.existant is None:
        article = Article(**valeurs)
    else:
        article = Article.objects.get(pk=ligne.existant.pk)
        valeurs.pop("reference", None)
        if ligne.action == "completer":
            for booleen in ("recurrent", "actif"):  # jamais « vides » : on ne les touche pas
                valeurs.pop(booleen, None)
        _affecter(article, valeurs, ligne.action)
    article.save()
    return article


def executer(imp, user):
    """Écrit les lignes valides, chacune dans sa transaction ; renvoie et enregistre le rapport."""
    lignes = analyser(imp)
    ecrire = _ecrire_client if imp.type == Importation.Type.CLIENTS else _ecrire_article
    compte = {"crees": 0, "mis_a_jour": 0, "ignores": 0, "erreurs": 0}
    details, crees = [], []
    for ligne in lignes:
        if ligne.action in ("erreur", "ignorer"):
            cle = "erreurs" if ligne.action == "erreur" else "ignores"
            compte[cle] += 1
            details.append({"ligne": ligne.numero, "action": ligne.action, "titre": ligne.titre,
                            "message": "; ".join(ligne.erreurs) or (_("Doublon : %(motif)s") % {"motif": ligne.motif})})
            continue
        try:
            with transaction.atomic():
                obj = ecrire(ligne, user)
        except ValidationError as e:
            compte["erreurs"] += 1
            details.append({"ligne": ligne.numero, "action": "erreur", "titre": ligne.titre,
                            "message": " ".join(e.messages)})
            continue
        except Exception as e:  # une ligne fautive ne doit pas bloquer les autres
            compte["erreurs"] += 1
            details.append({"ligne": ligne.numero, "action": "erreur", "titre": ligne.titre,
                            "message": (_("Écriture impossible (%(erreur)s)") % {"erreur": e.__class__.__name__})})
            continue
        if ligne.existant is None:
            compte["crees"] += 1
            crees.append(obj.pk)
        else:
            compte["mis_a_jour"] += 1
        entree = {"ligne": ligne.numero, "action": "creer" if ligne.existant is None else ligne.action,
                  "titre": str(obj), "pk": obj.pk,
                  "code": getattr(obj, "code_client", None) or getattr(obj, "reference", ""),
                  "message": ", ".join(ligne.avertissements)}
        details.append(entree)
    imp.rapport = {"compte": compte, "details": details, "crees": crees}
    imp.etat = Importation.Etat.TERMINEE
    imp.terminee_le = timezone.now()
    imp.save(update_fields=["rapport", "etat", "terminee_le"])
    return imp.rapport


# --- Fichiers à télécharger ----------------------------------------------------------

def _csv(rangs):
    tampon = io.StringIO()
    tampon.write("﻿")  # BOM : Excel ouvre le fichier en UTF-8 avec les accents
    ecrivain = csv.writer(tampon, delimiter=";", lineterminator="\r\n")
    ecrivain.writerows(rangs)
    return tampon.getvalue()


def modele_csv(type_):
    liste = cibles(type_)
    return _csv([[c.libelle for c in liste]] + [[c.exemples[i] for c in liste] for i in range(2)])


def lignes_rejetees_csv(imp):
    motifs = {d["ligne"]: d["message"] for d in imp.rapport.get("details", [])
              if d["action"] in ("erreur", "ignorer")}
    rangs = [imp.entetes + [_("Motif du rejet")]]
    rangs += [valeurs + [motifs[numero]] for numero, valeurs in imp.lignes if numero in motifs]
    return _csv(rangs)


def nom_type(type_):
    return TYPES[type_]["nom"]
