"""Markdown réduit de la documentation : rendu HTML (écran) et LaTeX (classe LaTeX du thème).

Syntaxe : ## et ### pour les titres, listes « - » et « 1. », tableaux « | a | b | »,
blocs ``` , **gras**, `code`. Deux marques propres au PSA :
- {{secret:cle}} cite un secret 1Password sans jamais l'écrire ; en LaTeX il devient
  \\importpassword{cle}, lu dans l'image disque chiffrée au moment de la compilation ;
- [[texte]] marque une zone à compléter, \\acompleter{texte} en LaTeX.
"""
import hashlib
import re
import unicodedata

from django.utils.html import escape
from django.utils.safestring import mark_safe

# La clé est le titre de l'élément 1Password : espaces et accents permis (« Exemple - Apple
# Business Manager »), pas d'accolade ni de retour à la ligne.
CLE = r"[^{}\n]+?"
RE_SECRET = re.compile(r"\{\{secret:\s*(" + CLE + r")\s*\}\}")
RE_A_COMPLETER = re.compile(r"\[\[[^\]]+\]\]")
_JETONS = re.compile(r"(\{\{secret:" + CLE + r"\}\}|\[\[[^\]]+\]\]|\*\*[^*]+\*\*|`[^`]+`)")
_TEX = {"\\": r"\textbackslash{}", "~": r"\textasciitilde{}", "^": r"\textasciicircum{}"}


def tex_echappe(texte):
    return re.sub(r"[\\&%$#_{}~^]", lambda m: _TEX.get(m.group(), "\\" + m.group()), str(texte))


def fichier_secret(cle):
    """Nom du fichier <nom>.txt que lit \\importpassword pour une clé. Une clé simple
    (lettres, chiffres, « _ », « - », « . ») garde son nom ; une autre (espaces, accents)
    devient un nom sûr pour LaTeX, suivi d'une empreinte courte qui évite les collisions."""
    if re.fullmatch(r"[A-Za-z0-9_-][A-Za-z0-9_.-]*", cle):
        return cle
    t = unicodedata.normalize("NFD", cle).encode("ascii", "ignore").decode()
    t = re.sub(r"[^A-Za-z0-9]+", "_", t).strip("_")[:60] or "secret"
    return f"{t}-{hashlib.sha256(cle.encode()).hexdigest()[:8]}"


def references(md):
    """Clés des secrets cités, dans l'ordre, sans doublon."""
    return list(dict.fromkeys(RE_SECRET.findall(md or "")))


def etat(md):
    if not (md or "").strip():
        return "vide"
    return "a_completer" if RE_A_COMPLETER.search(md) else "redigee"


def _en_ligne(texte, mode, secret):
    morceaux = []
    for i, t in enumerate(_JETONS.split(texte)):
        if i % 2 == 0:
            morceaux.append(tex_echappe(t) if mode == "tex" else escape(t))
        elif t.startswith("{{"):
            morceaux.append(secret(RE_SECRET.match(t).group(1)))
        elif t.startswith("[["):
            x = t[2:-2]
            morceaux.append(r"\acompleter{" + tex_echappe(x) + "}" if mode == "tex"
                            else f'<mark class="a-completer">{escape(x)}</mark>')
        elif t.startswith("**"):
            x = _en_ligne(t[2:-2], mode, secret)
            morceaux.append(r"\textbf{" + x + "}" if mode == "tex" else f"<b>{x}</b>")
        else:
            x = t[1:-1]
            morceaux.append(r"\texttt{" + tex_echappe(x) + "}" if mode == "tex" else f"<code>{escape(x)}</code>")
    return "".join(morceaux)


_DEBUT = re.compile(r"^```|^#{2,4}\s|^\s*[-*]\s|^\s*\d+[.)]\s|^\|")


def blocs(md):
    lignes, b, i = (md or "").replace("\r", "").split("\n"), [], 0
    while i < len(lignes):
        ligne = lignes[i]
        if not ligne.strip():
            i += 1
        elif ligne.startswith("```"):
            v, i = [], i + 1
            while i < len(lignes) and not lignes[i].startswith("```"):
                v.append(lignes[i])
                i += 1
            b.append(("code", "\n".join(v)))
            i += 1
        elif m := re.match(r"^(#{2,4})\s+(.*)", ligne):
            b.append(("titre", (len(m.group(1)), m.group(2))))
            i += 1
        elif re.match(r"^\s*[-*]\s", ligne) or re.match(r"^\s*\d+[.)]\s", ligne):
            num = bool(re.match(r"^\s*\d+[.)]\s", ligne))
            motif = r"^\s*\d+[.)]\s+" if num else r"^\s*[-*]\s+"
            v = []
            while i < len(lignes) and re.match(motif, lignes[i]):
                v.append(re.sub(motif, "", lignes[i]))
                i += 1
            b.append(("ol" if num else "ul", v))
        elif ligne.startswith("|"):
            rangs = []
            while i < len(lignes) and lignes[i].startswith("|"):
                r = lignes[i].strip()
                i += 1
                if re.fullmatch(r"\|?[\s:|-]+\|?", r):
                    continue
                rangs.append([c.strip() for c in r.strip("|").split("|")])
            b.append(("tableau", rangs))
        else:
            v = []
            while i < len(lignes) and lignes[i].strip() and not _DEBUT.match(lignes[i]):
                v.append(lignes[i])
                i += 1
            b.append(("p", " ".join(v)))
    return b


def _secret_html(cle):
    return f'<span class="secret-ref" data-cle="{escape(cle)}">{escape(cle)}</span>'


def html(md, secret=_secret_html):
    sortie = []
    for genre, v in blocs(md):
        if genre == "titre":
            n = v[0] + 1
            sortie.append(f"<h{n}>{_en_ligne(v[1], 'html', secret)}</h{n}>")
        elif genre in ("ul", "ol"):
            sortie.append(f"<{genre}>" + "".join(f"<li>{_en_ligne(x, 'html', secret)}</li>" for x in v) + f"</{genre}>")
        elif genre == "code":
            sortie.append(f"<pre>{escape(v)}</pre>")
        elif genre == "tableau":
            tete = "".join(f"<th>{_en_ligne(c, 'html', secret)}</th>" for c in v[0])
            corps = "".join("<tr>" + "".join(f"<td>{_en_ligne(c, 'html', secret)}</td>" for c in r) + "</tr>"
                            for r in v[1:])
            sortie.append(f'<div class="tableau-cadre"><table class="tableau"><thead><tr>{tete}</tr></thead>'
                          f"<tbody>{corps}</tbody></table></div>")
        else:
            sortie.append(f"<p>{_en_ligne(v, 'html', secret)}</p>")
    return mark_safe("".join(sortie))  # noqa: S308 (tout le texte est échappé ci-dessus)


def tex(md):
    def secret(cle):
        return r"\importpassword{" + fichier_secret(cle) + "}"
    sortie = []
    for genre, v in blocs(md):
        if genre == "titre":
            commande = {2: "subsection", 3: "subsubsection"}.get(v[0], "paragraph")
            sortie.append(f"\\{commande}{{{_en_ligne(v[1], 'tex', secret)}}}")
        elif genre in ("ul", "ol"):
            env = "itemize" if genre == "ul" else "enumerate"
            items = "\n".join(f"  \\item {_en_ligne(x, 'tex', secret)}" for x in v)
            sortie.append(f"\\begin{{{env}}}\n{items}\n\\end{{{env}}}")
        elif genre == "code":
            sortie.append("\\begin{verbatim}\n" + v + "\n\\end{verbatim}")
        elif genre == "tableau":
            n = max(len(r) for r in v)
            lignes = []
            for i, r in enumerate(v):
                cellules = [_en_ligne(c, "tex", secret) for c in r] + [""] * (n - len(r))
                if i == 0:
                    cellules = [r"\textbf{" + c + "}" for c in cellules]
                lignes.append("  " + " & ".join(cellules) + r" \\" + (r" \hline" if i == 0 else ""))
            sortie.append(f"\\begin{{tabularx}}{{\\textwidth}}{{{'|'.join(['X'] * n)}}}\n" + "\n".join(lignes)
                          + "\n\\end{tabularx}")
        else:
            sortie.append(_en_ligne(v, "tex", secret))
    return "\n\n".join(sortie)
