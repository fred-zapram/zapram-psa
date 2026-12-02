"""Fichiers produits à la demande : le .tex pour zapram.cls et le script du Mac.

Le .tex ne contient aucun secret (seulement \\importpassword{cle}). Le script, lancé sur
le Mac, met à jour l'image chiffrée du client dans Nextcloud depuis 1Password, compile
puis éjecte l'image. 1Password fait foi ; l'image sert de copie et de remise au client.
"""
import re

from django.utils import timezone

from config.theme import preambule_latex

from . import rendu
from .rendu import fichier_secret, tex_echappe

AUTEUR = r"\societeRepresentant"  # défini par l'identité du thème


def tex(doc, finale=False, garder_vides=True, racine_secrets=None):
    """`racine_secrets` : dossier des volumes de secrets, /Volumes par défaut (Mac) ; le serveur
    passe un dossier relatif de son répertoire de compilation temporaire."""
    options = doc.tlp + (",final" if finale else "")
    racine = racine_secrets or "/Volumes"
    lignes = [
        f"%% Généré par Zapram PSA le {timezone.localtime():%d/%m/%Y à %H:%M}",
        f"%% Aucun secret dans ce fichier : \\importpassword lit {racine}/{doc.volume}/<clé>.txt",
    ]
    if racine_secrets:
        lignes.append(f"\\def\\zapramsecretsroot{{{racine_secrets}}}")
    lignes += [
        *preambule_latex(),
        f"\\documentclass[{options}]{{zapram}}",
        "\\begin{document}",
        "",
        f"\\fancytitlepage{{{AUTEUR}}}{{Documentation permanente}}{{{tex_echappe(doc.client.nom)}}}",
        f"\\renewcommand{{\\sourcevolumeforpassword}}{{{doc.volume}}}",
        "\\customintro",
        "\\renewcommand{\\contentsname}{Sommaire}",
        "\\tableofcontents",
    ]
    partie = chapitre = None
    for s in doc.sections.all():
        if not s.contenu.strip() and not garder_vides:
            continue
        if s.partie != partie:
            lignes += ["", f"\\part{{{tex_echappe(s.partie)}}}"]
            partie, chapitre = s.partie, None
        if s.chapitre != chapitre:
            lignes += ["", f"\\chapter{{{tex_echappe(s.chapitre)}}}"]
            chapitre = s.chapitre
        if s.titre:
            lignes += ["", f"\\section{{{tex_echappe(s.titre)}}}"]
        lignes += ["", rendu.tex(s.contenu) if s.contenu.strip() else "\\acompleter{Section à rédiger}"]
    lignes += ["", "\\end{document}", ""]
    return "\n".join(lignes)


def script_mac(doc):
    cles = sorted(doc.references())
    dossier = doc.client.dossier_nextcloud.strip("/").replace('"', "")
    vol = doc.volume
    nom = doc.client.nom.replace("\n", " ")
    def zsh(texte):  # chaîne entre guillemets doubles de zsh
        return re.sub(r'([\\"$`])', r"\\\1", texte)
    copies = "\n".join(f'copier "{zsh(cle)}" "{fichier_secret(cle)}"' for cle in cles) or "# aucune référence"
    return f'''#!/bin/zsh
# Documentation permanente : {nom}
# 1Password fait foi. Ce script met à jour l'image chiffrée du client rangée dans
# Nextcloud, compile la documentation si un .tex est donné, puis éjecte l'image.
# Il ne contient aucun secret, seulement des références op://.
# Prérequis : op (brew install 1password-cli) relié à l'app 1Password
# (Réglages > Développeur), client Nextcloud synchronisé, latexmk.
# Usage : ./documentation-{vol}.sh ["Documentation permanente.tex"]
set -euo pipefail
NC_ROOT="${{NC_ROOT:-$HOME/Nextcloud}}"
DMG="$NC_ROOT/{dossier}/Documentation permanente/{vol}.dmg"
VOL="/Volumes/{vol}"
OPVAULT="{doc.coffre}"
DMG_PASS="op://$OPVAULT/dmg_{vol}/password"   # mot de passe de l'image, dans le même coffre

op vault get "$OPVAULT" >/dev/null             # Touch ID + vérification du coffre
if [ ! -f "$DMG" ]; then
  mkdir -p "${{DMG:h}}"
  op read --no-newline "$DMG_PASS" | hdiutil create -size 20m -fs APFS \\
    -encryption AES-256 -volname "{vol}" -stdinpass "$DMG" >/dev/null
  echo "Image créée : $DMG"
fi
[ -d "$VOL" ] || op read --no-newline "$DMG_PASS" | hdiutil attach -stdinpass -nobrowse "$DMG" >/dev/null
trap 'hdiutil detach "$VOL" >/dev/null 2>&1 || true' EXIT   # éjection même en cas d'erreur

tex_escape(){{ sed -e 's/\\\\/\\\\textbackslash /g' -e 's/[&%$#_{{}}]/\\\\&/g' -e 's/~/\\\\textasciitilde /g' -e 's/\\^/\\\\textasciicircum /g'; }}
copier(){{ op read --no-newline "op://$OPVAULT/$1/password" | tex_escape > "$VOL/$2.txt"; }}
{copies}
touch "$VOL/.marker"
echo "{len(cles)} secret(s) copiés de 1Password vers l'image."

if [ $# -ge 1 ]; then
  (cd "${{1:h}}" && latexmk -pdf "${{1:t}}")
  echo "PDF généré à côté de $1"
fi
'''
