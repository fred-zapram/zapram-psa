"""Compilation de la Documentation permanente sur le serveur, avec les secrets de 1Password.

Pour pouvoir générer le PDF depuis un PC ou un iPad, sans image disque ni outil `op` :
1. les secrets cités ({{secret:cle}}) sont lus dans le coffre « <code> - <nom> » du client par
   1Password Connect (jeton en lecture seule) ;
2. ils sont écrits, échappés pour LaTeX, dans secrets/<volume>/<cle>.txt d'un dossier
   temporaire (0700), là où \\importpassword de zapram.cls les attend ;
3. XeLaTeX compile (sans shell-escape, lecture limitée au dossier), puis le dossier est
   effacé. Rien n'est conservé ni journalisé à part qui a généré quoi, et quand.

La copie remise au client est un PDF chiffré AES-256. Son mot de passe n'est pas créé ici :
il est lu dans l'élément pdf_<volume> du coffre du client, à défaut dmg_<volume> (le mot de
passe de l'image disque, déjà connu du client), pour que le jeton Connect reste en lecture seule.
"""
import io
import re
import secrets as aleatoire

from annexes import latex

from . import generation, onepassword
from .rendu import fichier_secret, tex_echappe
from django.utils.translation import gettext as _

RACINE = "secrets"
_VOLUME_SUR = re.compile(r"[A-Za-z0-9_.-]+")


class ErreurGeneration(Exception):
    def __init__(self, message, journal=""):
        super().__init__(message)
        self.journal = journal


def disponible():
    """(possible, raison) : Connect configuré et XeLaTeX présent."""
    if not onepassword.actif():
        return False, _("1Password Connect n'est pas encore configuré sur le serveur.")
    if not latex.compilateur():
        return False, _("XeLaTeX n'est pas installé sur ce serveur.")
    return True, ""


def lire_secrets(doc):
    """({clé: valeur} des secrets cités et présents dans le coffre, [clés absentes])."""
    cites = doc.references()
    if not cites:
        return {}, []
    elements = {e.cle: e for e in onepassword.elements(doc.coffre)}
    valeurs = {cle: onepassword.valeur(elements[cle].coffre_id, elements[cle].id)
               for cle in cites if cle in elements}
    return valeurs, [cle for cle in cites if cle not in elements]


def noms_mot_de_passe_copie(doc):
    return [f"pdf_{doc.volume}", f"dmg_{doc.volume}"]


def mot_de_passe_copie(doc):
    """Le mot de passe de la copie client, lu dans 1Password (jamais généré ni stocké ici)."""
    elements = {e.cle: e for e in onepassword.elements(doc.coffre)}
    for nom in noms_mot_de_passe_copie(doc):
        e = elements.get(nom)
        if e is not None:
            valeur = onepassword.valeur(e.coffre_id, e.id)
            if valeur:
                return nom, valeur
    raise ErreurGeneration(
        (_("Aucun mot de passe pour la copie client : créez l'élément « %(valeur)s » (mot de passe) dans le coffre « %(coffre)s » de 1Password.") % {"valeur": noms_mot_de_passe_copie(doc)[0], "coffre": doc.coffre}))


def _caviarder(texte, valeurs):
    """Retire les secrets d'un extrait du journal LaTeX avant de l'afficher."""
    for v in sorted(valeurs, key=len, reverse=True):
        for forme in {v, tex_echappe(v)}:
            if forme.strip():
                texte = texte.replace(forme, "REDACTED")
    return texte


def pdf(doc, finale=False, garder_vides=True):
    """(octets du PDF avec les secrets, [clés absentes du coffre]). Lève ErreurGeneration
    ou onepassword.ErreurConnect."""
    if not _VOLUME_SUR.fullmatch(doc.volume):
        raise ErreurGeneration((_("Nom d'image disque « %(volume)s » refusé : lettres, chiffres, « - », « _ » ou « . » seulement.") % {"volume": doc.volume}))
    valeurs, manquants = lire_secrets(doc)
    fichiers = [(f"{RACINE}/{doc.volume}/{fichier_secret(cle)}.txt", tex_echappe(v).encode())
                for cle, v in valeurs.items()]
    source = generation.tex(doc, finale=finale, garder_vides=garder_vides, racine_secrets=RACINE)
    try:
        octets = latex.compiler(source, fichiers=fichiers, nom="documentation")
    except latex.ErreurCompilation as e:
        raise ErreurGeneration(str(e), _caviarder(e.journal, valeurs.values())) from None
    finally:
        valeurs.clear()
        fichiers.clear()
    return octets, manquants


def chiffrer(octets, mot_de_passe):
    """PDF chiffré AES-256 : il faut le mot de passe pour l'ouvrir ; impression permise,
    modification interdite (mot de passe propriétaire aléatoire, jeté aussitôt)."""
    import pikepdf
    sortie = io.BytesIO()
    with pikepdf.open(io.BytesIO(octets)) as document:
        document.save(sortie, encryption=pikepdf.Encryption(
            user=mot_de_passe, owner=aleatoire.token_urlsafe(32), R=6, aes=True,
            allow=pikepdf.Permissions(modify_annotation=False, modify_assembly=False, modify_form=False,
                                      modify_other=False)))
    return sortie.getvalue()
