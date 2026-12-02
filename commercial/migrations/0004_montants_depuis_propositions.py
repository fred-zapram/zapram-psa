"""Aligne une fois le montant des affaires existantes sur leur proposition de référence."""
from decimal import Decimal

from django.db import migrations


def aligner(apps, schema_editor):
    Opportunite = apps.get_model("commercial", "Opportunite")
    for o in Opportunite.objects.prefetch_related("propositions__lignes"):
        retenues = [p for p in o.propositions.all() if p.statut != "refusee" and p.lignes.all()]
        if not retenues:
            continue
        ref = max(retenues, key=lambda p: (p.statut == "acceptee", p.version, p.pk))
        lignes = list(ref.lignes.all())

        def total(recurrent):
            return sum(((l.quantite * l.prix_unitaire).quantize(Decimal("0.01"))
                        for l in lignes if l.recurrent == recurrent), Decimal("0"))
        Opportunite.objects.filter(pk=o.pk).update(montant_ht=total(False), montant_mensuel=total(True))


class Migration(migrations.Migration):
    dependencies = [("commercial", "0003_libelle_client")]
    operations = [migrations.RunPython(aligner, migrations.RunPython.noop)]
