"""Lecture minimale des catalogues .po (sans dépendance), pour les tests et contrôles."""
import ast
import gettext


def entrees(chemin):
    """Les entrées d'un .po : dicts {msgid, msgid_plural, msgstr: [..], fuzzy}. En-tête exclu.
    Une entrée avec msgctxt a pour msgid « contexte\x04texte », comme dans le .mo."""
    res, e, champ = [], None, None

    def fermer():
        if e is not None and e["msgid"]:
            contexte = e.pop("msgctxt", "")
            if contexte:  # même clé que dans le .mo : « contexte\x04texte »
                e["msgid"] = f"{contexte}\x04{e['msgid']}"
            res.append(e)

    with open(chemin, encoding="utf-8") as f:
        for ligne in f:
            ligne = ligne.strip()
            if not ligne:
                continue
            if ligne.startswith("#~"):
                continue
            if ligne.startswith("#,"):
                fermer()
                e, champ = {"msgid": "", "msgid_plural": "", "msgstr": [], "fuzzy": "fuzzy" in ligne}, None
                continue
            if ligne.startswith("#"):
                continue
            mot, _, reste = ligne.partition(" ")
            if ligne.startswith('"'):
                valeur = ast.literal_eval(ligne)
                if champ == "msgstr":
                    e["msgstr"][-1] += valeur
                else:
                    e[champ] += valeur
                continue
            valeur = ast.literal_eval(reste)
            if mot == "msgctxt":
                if e is None or e["msgid"] or e["msgstr"]:
                    fermer()
                    e = {"msgid": "", "msgid_plural": "", "msgstr": [], "fuzzy": False}
                e["msgctxt"], champ = valeur, "msgctxt"
            elif mot == "msgid":
                if e is None or e["msgid"] or e["msgstr"]:
                    fermer()
                    e = {"msgid": "", "msgid_plural": "", "msgstr": [], "fuzzy": False}
                e["msgid"], champ = valeur, "msgid"
            elif mot == "msgid_plural":
                e["msgid_plural"], champ = valeur, "msgid_plural"
            elif mot.startswith("msgstr"):
                e["msgstr"].append(valeur)
                champ = "msgstr"
    fermer()
    return res


def catalogue_mo(chemin):
    with open(chemin, "rb") as f:
        return gettext.GNUTranslations(f)._catalog
