"""Proposition commerciale : production du .tex (classe zapram.cls) et compilation en PDF.

La classe et l'identité neutre sont dans annexes/latex/ ; l'identité et le logo de la société
viennent du thème actif (themes/<nom>/latex/), qui les remplace à la compilation.
La compilation se fait côté serveur avec XeLaTeX (installé dans
l'image Docker), sans shell-escape, dans un dossier temporaire effacé ensuite.
Tout le texte saisi passe par documentation.rendu, qui échappe les caractères LaTeX.
"""
import shutil
import subprocess
import tempfile
from decimal import Decimal
from pathlib import Path

from django.utils import timezone, translation

from config.theme import dossier_latex, preambule_latex

from documentation.rendu import tex as md_tex
from documentation.rendu import tex_echappe
from langues.nombres import montant
from django.utils.formats import date_format
from django.utils.translation import gettext as _
from langues.services import en_langue_documents

DOSSIER_LATEX = Path(__file__).resolve().parent / "latex"
AUTEUR = r"\societeRepresentant"  # défini par l'identité du thème
DELAI_COMPILATION = 45  # secondes : gunicorn coupe à 60


class ErreurCompilation(Exception):
    def __init__(self, message, journal=""):
        super().__init__(message)
        self.journal = journal


def compilateur():
    return shutil.which("xelatex")


def _euros(valeur):
    """Montant en devise principale, à la française (le document est en français) : « 12~345,60~\\$ »."""
    with translation.override("fr"):
        texte = montant(Decimal(valeur), 2)
    return tex_echappe(texte).replace("\u202f", "~").replace("\u00a0", "~")


def _nombre(valeur):
    v = Decimal(valeur).normalize()
    texte = f"{v:f}".replace(".", ",")
    return texte


def _tableau_couts(lignes, mensuel):
    if not lignes:
        return []
    corps = [r"\begin{tabularx}{\textwidth}{Xrrr}",
             r"\textbf{Prestation} & \textbf{Quantité} & \textbf{Prix unitaire HT} & \textbf{Total HT} \\ \hline\endhead"]
    total = Decimal(0)
    for l in lignes:
        total += l.total
        remise = Decimal(getattr(l, "remise", 0) or 0)
        libelle = tex_echappe(l.libelle) + ((_(" (remise %(nombre)s~\\%%)") % {"nombre": _nombre(remise)}) if remise else "")
        prix = getattr(l, "prix_remise", l.prix_unitaire)
        corps.append(f"{libelle} & {_nombre(l.quantite)} & {_euros(prix)} & {_euros(l.total)} \\\\")
    corps.append(r"\bottomrule")
    libelle = _("Total par mois") if mensuel else _("Total")
    corps.append(f"\\textbf{{{libelle}}} & & & \\textbf{{{_euros(total)}}} \\\\")
    if mensuel:
        corps.append(f"\\textbf{{Total par an}} & & & \\textbf{{{_euros(total * 12)}}} \\\\")
    corps.append(r"\end{tabularx}")
    return corps


def _sous_chapitre(md):
    """Texte placé directement sous un chapitre : ## devient une section (2.1), ### une sous-section."""
    return (md_tex(md).replace("\\subsection{", "\\section{").replace("\\subsubsection{", "\\subsection{"))


def _figure(nom_fichier, legende):
    return [r"\begin{figure}[H]", r"\centering",
            f"\\includegraphics[keepaspectratio,width=\\textwidth,height=.75\\textheight]{{images/{nom_fichier}}}",
            f"\\caption*{{{tex_echappe(legende)}}}", r"\end{figure}"]


@en_langue_documents
def tex(pc, images=(), finale=False):
    """Le .tex complet. `images` : [(nom du fichier dans images/, légende)]."""
    devis = pc.devis
    client = devis.opportunite.client
    options = pc.tlp + (",final" if finale else "")
    L = [
        f"%% Proposition commerciale {devis.numero} générée par Zapram PSA le {timezone.localtime():%d/%m/%Y à %H:%M}",
        *preambule_latex(),
        f"\\documentclass[{options}]{{zapram}}",
        r"\usepackage{caption}",
        f"\\newcommand{{\\CustomerName}}{{{tex_echappe(client.nom)}}}",
        r"\begin{document}",
        "",
        f"\\fancytitlepage{{{AUTEUR}}}{{{tex_echappe(pc.titre)}}}{{\\CustomerName}}",
        r"\customintro",
    ]
    if pc.contexte.strip():
        L += ["", r"\abstract{", md_tex(pc.contexte), "}"]
    if pc.si_existant.strip() or pc.besoins.strip():
        L += ["", r"\chapter{État des lieux}"]
        if pc.si_existant.strip():
            L += [r"\section{Situation actuelle}", "", md_tex(pc.si_existant)]
        if pc.besoins.strip():
            L += ["", r"\section{Besoins exprimés}", "", md_tex(pc.besoins)]
    L += ["", r"\chapter{Proposition}"]
    if pc.solution.strip():
        L += ["", _sous_chapitre(pc.solution)]
    if images:
        L += ["", r"\section{Schémas}"]
        for nom, legende in images:
            L += _figure(nom, legende)
    if pc.mise_en_oeuvre.strip():
        L += ["", r"\section{Mise en œuvre}", "", md_tex(pc.mise_en_oeuvre)]
    if pc.inclure_couts:
        lignes = list(devis.lignes.all())
        ponctuel = [l for l in lignes if not l.recurrent]
        mensuel = [l for l in lignes if l.recurrent]
        L += ["", r"\pagebreak", r"\section{Résumé des coûts}"]
        if ponctuel:
            L += ["", r"\subsection{Mise en place}", ""] + _tableau_couts(ponctuel, False)
        if mensuel:
            L += ["", r"\subsection{Abonnements}", ""] + _tableau_couts(mensuel, True)
        L += ["", (_("Le détail chiffré fait l'objet du devis n°~%(tex_echappe)s joint à la présente proposition, valable jusqu'au %(validite)s. Montants hors taxes.") % {"tex_echappe": tex_echappe(devis.numero), "validite": date_format(devis.validite, "SHORT_DATE_FORMAT")})]
    if pc.support.strip():
        L += ["", r"\chapter{Contrat de support}", "", _sous_chapitre(pc.support)]
    L += ["", r"\end{document}", ""]
    return "\n".join(L)


def compiler(source, images=(), fichiers=(), nom="proposition"):
    """Compile le .tex en PDF. `images` : [(nom, octets)] rangés dans images/ ; `fichiers` :
    [(chemin relatif, octets)] ajoutés au dossier (secrets de la documentation). Renvoie les
    octets du PDF. Le dossier temporaire (0700) est effacé à la sortie, même en cas d'erreur."""
    xelatex = compilateur()
    if not xelatex:
        raise ErreurCompilation(_("XeLaTeX n'est pas installé sur ce serveur."))
    with tempfile.TemporaryDirectory(prefix=f"{nom}-") as dossier:
        d = Path(dossier)
        for source_latex in (DOSSIER_LATEX, dossier_latex()):  # le thème remplace l'identité neutre
            for f in (source_latex.iterdir() if source_latex else ()):
                if f.is_file():
                    shutil.copy(f, d / f.name)
        (d / "images").mkdir()
        for nom, octets in images:
            (d / "images" / nom).write_bytes(octets)
        for chemin, octets in fichiers:
            cible = (d / chemin).resolve()
            if d.resolve() not in cible.parents:
                raise ErreurCompilation(_("Chemin de fichier refusé."))
            cible.parent.mkdir(parents=True, exist_ok=True)
            cible.write_bytes(octets)
        (d / f"{nom}.tex").write_text(source, encoding="utf-8")
        commande = [xelatex, "-no-shell-escape", "-interaction=nonstopmode", "-halt-on-error", f"{nom}.tex"]
        # Deux passes : sommaire et « page x/y ».
        for _x in range(2):
            try:
                r = subprocess.run(commande, cwd=d, capture_output=True, timeout=DELAI_COMPILATION,  # noqa: S603
                                   env={"PATH": "/usr/bin:/bin", "HOME": dossier, "TEXMFVAR": f"{dossier}/texmf-var",
                                        "openin_any": "p", "openout_any": "p"})
            except subprocess.TimeoutExpired as e:
                raise ErreurCompilation(_("La compilation a pris trop de temps.")) from e
            if r.returncode != 0:
                log = d / f"{nom}.log"
                journal = log.read_text(errors="replace") if log.exists() else ""
                raise ErreurCompilation(_("La compilation LaTeX a échoué."), _extrait_erreur(journal or r.stdout.decode(errors="replace")))
        return (d / f"{nom}.pdf").read_bytes()


def _extrait_erreur(journal):
    """Les lignes utiles du journal : à partir de la première erreur « ! »."""
    lignes = journal.splitlines()
    for i, ligne in enumerate(lignes):
        if ligne.startswith("!"):
            return "\n".join(lignes[i:i + 8])
    return "\n".join(lignes[-15:])
