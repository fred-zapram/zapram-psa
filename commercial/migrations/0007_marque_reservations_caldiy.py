"""Réservations cal.diy : la marque des activités ne cite plus l'adresse du serveur cal.diy.

« Réservation cal.<domaine> <uid>[ : …] » devient « Réservation cal.diy <uid>[ : …] », pour que
les annulations et déplacements arrivés après la mise à jour retrouvent encore leur activité.
"""
import re

from django.db import migrations

ANCIENNE = re.compile(r"^Réservation cal\.(?!diy )\S+ ")


def renommer(apps, schema_editor):
    Activite = apps.get_model("commercial", "Activite")
    for a in Activite.objects.filter(resultat__startswith="Réservation cal.").exclude(
            resultat__startswith="Réservation cal.diy "):
        nouveau = ANCIENNE.sub("Réservation cal.diy ", a.resultat, count=1)
        if nouveau != a.resultat:
            Activite.objects.filter(pk=a.pk).update(resultat=nouveau)


class Migration(migrations.Migration):
    dependencies = [("commercial", "0006_libelles_devis")]
    operations = [migrations.RunPython(renommer, migrations.RunPython.noop)]
