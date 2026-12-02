"""Code client CUAAMM-XXXX et dossiers Nextcloud nommés par ce code.

Les clients existants reçoivent leur code dans l'ordre de création (le mois est
celui de leur création). Leur dossier Nextcloud, s'il suivait l'ancienne règle
<racine>/<NOM EN MAJUSCULES>/, prend le nouveau nom <racine>/<code client>/ ;
`manage.py dossiers_code_client` déplace ensuite les dossiers réels dans Nextcloud.
"""
from django.conf import settings
from django.db import migrations, models
from django.utils import timezone


def attribuer_codes(apps, schema_editor):
    Client = apps.get_model("clients", "Client")
    racine = settings.NEXTCLOUD_RACINE_CLIENTS
    for numero, client in enumerate(Client.objects.order_by("cree_le", "pk"), start=1):
        cree = timezone.localtime(client.cree_le) if client.cree_le else timezone.localtime()
        client.code_client = f"CU{cree:%y%m}-{numero:04d}"
        ancien = f"{racine}/{client.nom.upper()}/"
        if not client.dossier_nextcloud or client.dossier_nextcloud == ancien:
            client.dossier_nextcloud = f"{racine}/{client.code_client}/"
        client.save(update_fields=["code_client", "dossier_nextcloud"])


def retirer_codes(apps, schema_editor):
    Client = apps.get_model("clients", "Client")
    racine = settings.NEXTCLOUD_RACINE_CLIENTS
    for client in Client.objects.all():
        if client.dossier_nextcloud == f"{racine}/{client.code_client}/":
            client.dossier_nextcloud = f"{racine}/{client.nom.upper()}/"
            client.save(update_fields=["dossier_nextcloud"])


class Migration(migrations.Migration):

    dependencies = [
        ("clients", "0002_grille_deplacements"),
    ]

    operations = [
        migrations.AddField(
            model_name="client",
            name="code_client",
            field=models.CharField(max_length=12, null=True, editable=False, verbose_name="code client"),
        ),
        migrations.RunPython(attribuer_codes, retirer_codes),
        migrations.AlterField(
            model_name="client",
            name="code_client",
            field=models.CharField(
                editable=False, max_length=12, unique=True, verbose_name="code client",
                help_text="CUAAMM-XXXX, attribué à la création et jamais modifié : "
                          "année et mois de création, puis numéro de client."),
        ),
        migrations.AlterField(
            model_name="client",
            name="code",
            field=models.SlugField(
                blank=True, max_length=20, unique=True, verbose_name="sigle",
                help_text="Abréviation interne (ex. CMA). Remplie automatiquement si laissée vide."),
        ),
        migrations.AlterField(
            model_name="client",
            name="dossier_nextcloud",
            field=models.CharField(
                blank=True, max_length=300, verbose_name="dossier Nextcloud",
                help_text="Chemin du dossier client, nommé par le code client."),
        ),
    ]
