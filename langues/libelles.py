"""Noms des champs et des modèles dans la langue de l'utilisateur.

Beaucoup de champs n'ont pas de nom traduisible : Django le tire du nom du champ (« devis »,
« statut ») ou d'une chaîne simple (« sigle »). Leur donner un `verbose_name=gettext_lazy(...)`
dans le modèle créerait une migration par champ. On les traduit donc au démarrage, sans toucher
à ce que voient les migrations (`_verbose_name` et `Meta.original_attrs` restent tels quels).

Les textes à traduire sont listés dans `libelles_modeles.py` pour makemessages ; un test vérifie
que la liste est complète."""
from django.apps import apps
from django.utils.functional import Promise
from django.utils.translation import gettext_lazy


def applications_du_projet():
    from django.conf import settings
    racine = str(settings.BASE_DIR)
    return [a for a in apps.get_app_configs() if a.path.startswith(racine)]


def noms_a_traduire():
    """(objet, attribut, texte) de chaque nom de champ ou de modèle qui n'est pas traduisible."""
    for app in applications_du_projet():
        for modele in app.get_models():
            meta = modele._meta
            for attr in ("verbose_name", "verbose_name_plural"):
                valeur = getattr(meta, attr)
                # Sans Meta.verbose_name_plural, Django le compose (« ticket » + « s ») : à traduire aussi.
                if not isinstance(valeur, Promise) or attr not in meta.original_attrs:
                    yield meta, attr, str(valeur)
            for champ in meta.get_fields():
                if getattr(champ, "auto_created", False) or not hasattr(champ, "verbose_name"):
                    continue
                if isinstance(champ.verbose_name, str) and not isinstance(champ.verbose_name, Promise):
                    yield champ, "verbose_name", champ.verbose_name


TRADUITS = set()  # textes passés par gettext_lazy au démarrage (vérifiés par les tests)


def traduire_noms_des_modeles():
    for objet, attr, texte in list(noms_a_traduire()):
        setattr(objet, attr, gettext_lazy(texte))
        TRADUITS.add(texte)


def ecrire_liste(chemin):
    """Régénère libelles_modeles.py (python manage.py shell -c "...ecrire_liste(...)")."""
    lignes = "".join(f"    _({t!r}),\n" for t in sorted(TRADUITS, key=str.lower))
    with open(chemin, "w", encoding="utf-8") as f:
        f.write('"""Noms de champs et de modèles traduits au démarrage (voir libelles.py). Liste générée par\n'
                'langues.libelles.ecrire_liste ; ne pas éditer à la main."""\n'
                "from django.utils.translation import gettext_noop as _\n\nLIBELLES = [\n" + lignes + "]\n")
