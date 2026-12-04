"""Ajout des pièces jointes, génération de la proposition commerciale, annexes pour la signature."""
import mimetypes
import posixpath

from django.core.exceptions import ValidationError
from django.core.files.base import ContentFile
from django.db import transaction
from django.db.models import Max
from django.utils import timezone
from django.utils.text import get_valid_filename

from . import latex
from .models import TAILLE_MAX, PieceJointeDevis, PropositionCommerciale
from django.utils.translation import gettext as _

EXTENSIONS = {".pdf", ".png", ".jpg", ".jpeg", ".csv", ".xlsx", ".docx", ".pptx", ".zip", ".txt"}


def _ordre_suivant(devis):
    return (devis.pieces_jointes.aggregate(m=Max("ordre"))["m"] or 0) + 1


def ajouter_fichiers(devis, fichiers, origine, utilisateur=None, lien=""):
    """Range les fichiers dans Nextcloud et crée les pièces. Lève ValidationError si un fichier est refusé."""
    for f in fichiers:
        ext = posixpath.splitext(f.name)[1].lower()
        if ext not in EXTENSIONS:
            raise ValidationError((_("« %(name)s » : format non accepté (%(join)s).") % {"name": f.name, "join": ', '.join(sorted(EXTENSIONS))}))
        if f.size > TAILLE_MAX:
            raise ValidationError((_("« %(name)s » dépasse %(valeur)s Mo.") % {"name": f.name, "valeur": TAILLE_MAX // (1024 * 1024)}))
    pieces = []
    for f in fichiers:
        type_mime = f.content_type or mimetypes.guess_type(f.name)[0] or ""
        if type_mime == "application/octet-stream":
            type_mime = mimetypes.guess_type(f.name)[0] or type_mime
        pj = PieceJointeDevis(devis=devis, origine=origine, nom=f.name[:255], taille=f.size,
                              type_mime=type_mime[:100], lien=lien, ajoutee_par=utilisateur,
                              ordre=_ordre_suivant(devis))
        pj.joindre_signature = pj.est_pdf
        pj.dans_proposition = origine == PieceJointeDevis.Origine.UNIFI and pj.est_image
        pj.fichier.save(f.name, f, save=False)
        pj.save()
        pieces.append(pj)
    if lien and not fichiers:
        pieces.append(PieceJointeDevis.objects.create(
            devis=devis, origine=origine, lien=lien, nom=lien[:255], joindre_signature=False,
            ajoutee_par=utilisateur, ordre=_ordre_suivant(devis)))
    return pieces


def images_de(devis):
    """Images cochées « insérer dans la proposition » : [(nom dans images/, légende, pièce)]."""
    sortie = []
    for i, pj in enumerate(devis.pieces_jointes.filter(dans_proposition=True).exclude(fichier=""), 1):
        if pj.est_image:
            ext = posixpath.splitext(pj.nom)[1].lower()
            legende = posixpath.splitext(pj.nom)[0]
            sortie.append((f"figure-{i}{ext}", legende, pj))
    return sortie


def source_tex(pc, finale=False):
    return latex.tex(pc, [(nom, legende) for nom, legende, _ in images_de(pc.devis)], finale=finale)


def generer_pdf(pc, finale=False, utilisateur=None):
    """Compile la proposition et la range à côté du devis (remplace le PDF précédent)."""
    devis = pc.devis
    images = []
    for nom, _legende, pj in images_de(devis):
        with pj.fichier.open("rb") as f:
            images.append((nom, f.read()))
    octets = latex.compiler(source_tex(pc, finale=finale), images)
    nom = get_valid_filename((_("%(numero)s - Proposition commerciale.pdf") % {"numero": devis.numero}))
    with transaction.atomic():
        ancien = pc.pdf
        pj = PieceJointeDevis(devis=devis, origine=PieceJointeDevis.Origine.PROPOSITION, nom=nom,
                              taille=len(octets), type_mime="application/pdf", ajoutee_par=utilisateur,
                              joindre_signature=pc.joindre_signature, ordre=0)
        if ancien is not None:
            ancien.supprimer()  # avant d'écrire : le nouveau PDF garde le même nom dans Nextcloud
        pj.fichier.save(nom, ContentFile(octets), save=False)
        pj.save()
        maintenant = timezone.now()
        PropositionCommerciale.objects.filter(pk=pc.pk).update(
            pdf=pj, finale=finale, generee_le=maintenant, modifiee_le=maintenant)
    pc.refresh_from_db()
    return pj


def annexes_pdf(devis):
    """PDF à joindre au devis pour la signature, dans l'ordre : [(nom, octets)].

    La proposition commerciale d'abord (si cochée), puis les pièces PDF cochées.
    """
    sortie = []
    pc = getattr(devis, "proposition_commerciale", None) if _a_proposition(devis) else None
    pieces = list(devis.pieces_jointes.filter(joindre_signature=True).exclude(fichier=""))
    if pc and pc.pdf_id and pc.joindre_signature:
        pieces = [pc.pdf] + [p for p in pieces if p.pk != pc.pdf_id]
    else:
        pieces = [p for p in pieces if p.origine != PieceJointeDevis.Origine.PROPOSITION]
    for pj in pieces:
        if not pj.est_pdf:
            continue
        with pj.fichier.open("rb") as f:
            sortie.append((pj.nom, f.read()))
    return sortie


def _a_proposition(devis):
    return PropositionCommerciale.objects.filter(devis=devis).exists()
