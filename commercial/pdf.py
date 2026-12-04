"""PDF du devis, aux couleurs du thème de l'installation, et dossier à signer (devis + annexes).

Le devis est mis en page en HTML (gabarit ``commercial/devis_pdf.html``) puis converti par WeasyPrint.
Pour la signature électronique, la case « Signature du client » et la date deviennent de vrais champs
de formulaire PDF : Sign (Docuseal, édition libre) les reconnaît à l'import et y place lui-même les
zones à remplir, sans rien dessiner à la main.
"""
import io
import logging
from decimal import ROUND_HALF_UP, Decimal
from pathlib import Path

from django.conf import settings
from django.template.loader import render_to_string
from django.utils import timezone

from config.theme import chemin_local, theme_actif
from django.utils.translation import gettext as _
from langues.services import en_langue_documents

logger = logging.getLogger(__name__)

STATIQUE = Path(settings.BASE_DIR) / "static" / "zapram"

# Noms des champs de formulaire du PDF à signer (repris tels quels par Docuseal).
CHAMP_SIGNATURE = "Signature du client"  # noms des champs du PDF, lus par Docuseal : ne pas traduire
CHAMP_DATE = "Date de signature"
CHAMP_NOM = "Nom et qualité du signataire"


def _deux(x):
    return Decimal(x).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)


def totaux(prop):
    """Totaux HT, TVA et TTC du devis (taux unique, réglage DEVIS_TVA_TAUX)."""
    taux = Decimal(str(settings.DEVIS_TVA_TAUX))
    ponctuel, mensuel = prop.total_ponctuel, prop.total_mensuel
    return {
        "taux": taux,
        "ponctuel_ht": ponctuel, "ponctuel_tva": _deux(ponctuel * taux / 100),
        "ponctuel_ttc": _deux(ponctuel * (100 + taux) / 100),
        "mensuel_ht": mensuel, "mensuel_tva": _deux(mensuel * taux / 100),
        "mensuel_ttc": _deux(mensuel * (100 + taux) / 100),
    }


def contexte_devis(prop, pour_signature=False):
    o = prop.opportunite
    client = o.client
    site = client.sites.first() if hasattr(client, "sites") else None
    lignes = list(prop.lignes.all())
    return {
        "prop": prop, "o": o, "client": client, "site": site, "contact": o.contact,
        "lignes": lignes, "remises": any(l.remise for l in lignes),
        "t": totaux(prop), "emetteur": settings.DEVIS_EMETTEUR,
        "mentions": settings.DEVIS_MENTIONS, "date": prop.envoyee_le or timezone.localdate(),
        "pour_signature": pour_signature,
        "statique": STATIQUE.as_uri(),
        "couleurs": theme_actif()["couleurs"],
        "logo": Path(chemin_local("logo")).as_uri() if chemin_local("logo") else "",
        "champs": {"signature": CHAMP_SIGNATURE, "date": CHAMP_DATE, "nom": CHAMP_NOM},
    }


@en_langue_documents
def html_devis(prop, pour_signature=False):
    return render_to_string("commercial/devis_pdf.html", contexte_devis(prop, pour_signature))


@en_langue_documents
def pdf_devis(prop, pour_signature=False):
    """Octets du PDF du devis. pour_signature : champs de formulaire pour Sign."""
    from weasyprint import HTML  # import tardif : bibliothèques système (Pango) chargées au besoin

    pdf = HTML(string=html_devis(prop, pour_signature), base_url=STATIQUE.as_uri() + "/").write_pdf(
        pdf_forms=pour_signature)
    if pour_signature:
        pdf = _champ_signature(pdf)
    return pdf


def _champ_signature(pdf):
    """Transforme le champ texte « Signature du client » en champ de signature (/Sig).

    WeasyPrint ne sait produire que des champs texte ; Docuseal reconnaît le type /Sig et en fait
    une zone de signature manuscrite.
    """
    from pypdf import PdfReader, PdfWriter
    from pypdf.generic import NameObject

    lecteur = PdfReader(io.BytesIO(pdf))
    ecrivain = PdfWriter(clone_from=lecteur)
    for page in ecrivain.pages:
        for annot in page.get("/Annots") or []:
            objet = annot.get_object()
            if objet.get("/T") == CHAMP_SIGNATURE:
                objet[NameObject("/FT")] = NameObject("/Sig")
                for cle in ("/V", "/DV", "/MaxLen", "/Ff"):
                    if cle in objet:
                        del objet[cle]
    sortie = io.BytesIO()
    ecrivain.write(sortie)
    return sortie.getvalue()


def annexes(prop):
    """Pièces jointes des autres modules (signal collecter_annexes) : [(nom, octets_pdf)]."""
    from .signaux import collecter_annexes

    resultat = []
    for receiver, reponse in collecter_annexes.send_robust(sender=type(prop), proposition=prop):
        if isinstance(reponse, Exception):
            logger.error("Annexes du devis %s : %s a échoué : %s", prop.numero, receiver, reponse)
            raise reponse
        for nom, octets in reponse or []:
            if not octets or not bytes(octets[:5]).startswith(b"%PDF"):
                logger.warning("Annexe « %s » ignorée : ce n'est pas un PDF.", nom)
                continue
            resultat.append((nom, octets))
    return resultat


def pdf_a_signer(prop):
    """Devis (avec champs de signature) suivi de ses annexes, en un seul PDF.

    Renvoie (octets, noms des annexes ajoutées).
    """
    devis = pdf_devis(prop, pour_signature=True)
    pieces = annexes(prop)
    if not pieces:
        return devis, []
    from pypdf import PdfReader, PdfWriter

    ecrivain = PdfWriter(clone_from=PdfReader(io.BytesIO(devis)))
    for nom, octets in pieces:
        lecteur = PdfReader(io.BytesIO(octets))
        if lecteur.is_encrypted:
            raise ValueError(_("L'annexe « %(nom)s » est protégée par un mot de passe : impossible de la joindre.") % {"nom": nom})
        # Les champs de formulaire des annexes sont aplatis : seul le devis porte des zones à remplir.
        ecrivain.append(lecteur, import_outline=False, excluded_fields=["/Annots", "/AcroForm"])
    sortie = io.BytesIO()
    ecrivain.write(sortie)
    return sortie.getvalue(), [nom for nom, _octets in pieces]
