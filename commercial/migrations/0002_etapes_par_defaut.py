"""Étapes du pipeline par défaut (document d'architecture, lot 2)."""
from django.db import migrations

ETAPES = [
    ("Découverte", 10, "en_cours"),
    ("Qualification", 25, "en_cours"),
    ("Proposition envoyée", 50, "en_cours"),
    ("Négociation", 75, "en_cours"),
    ("Gagnée", 100, "gagnee"),
    ("Perdue", 0, "perdue"),
]


def creer(apps, schema_editor):
    Etape = apps.get_model("commercial", "Etape")
    if not Etape.objects.exists():
        for i, (nom, proba, nature) in enumerate(ETAPES, start=1):
            Etape.objects.create(nom=nom, ordre=i * 10, probabilite=proba, nature=nature)


class Migration(migrations.Migration):
    dependencies = [("commercial", "0001_initial")]
    operations = [migrations.RunPython(creer, migrations.RunPython.noop)]
