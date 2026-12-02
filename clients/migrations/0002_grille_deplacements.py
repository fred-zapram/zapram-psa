"""Ancienne création d'une grille de déplacement de départ.

Une nouvelle installation commence avec une grille vide (tout déplacement « sur devis ») : chaque
société saisit ses tranches dans Produits et services › Déplacements. Les installations qui ont déjà
appliqué cette migration gardent leur grille. Une grille d'exemple : `manage.py donnees_demo`.
"""
from django.db import migrations


def creer(apps, schema_editor):
    return


class Migration(migrations.Migration):
    dependencies = [("clients", "0001_initial")]
    operations = [migrations.RunPython(creer, migrations.RunPython.noop)]
