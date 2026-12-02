"""Trois modèles de tâches de départ, à modifier ou retirer dans Projets › Modèles de tâches."""
from django.db import migrations

MODELES = {
    "Installation réseau UniFi": (
        "Du relevé sur site à la recette : passerelle, switchs, bornes Wi-Fi.",
        [("Préparation", "Relevé du site et plan d'implantation", 60, 0),
         ("Préparation", "Commander et réceptionner le matériel", 30, 2),
         ("Préparation", "Préconfigurer la console UniFi (réseaux, VLAN, Wi-Fi)", 90, 5),
         ("Installation", "Poser et brasser les équipements", 180, 7),
         ("Installation", "Mettre à jour les firmwares, adopter les équipements", 45, 7),
         ("Recette", "Tester la couverture Wi-Fi et les débits", 45, 7),
         ("Recette", "Mettre à jour la Documentation permanente du client", 30, 8),
         ("Recette", "Faire signer le procès-verbal de recette", 15, 8)]),
    "Arrivée d'un utilisateur": (
        "Onboarding : compte, poste, accès, prise en main.",
        [("Comptes", "Créer le compte (messagerie, Authentik, annuaire)", 20, 0),
         ("Comptes", "Ouvrir les accès aux applications et dossiers partagés", 20, 0),
         ("Poste", "Préparer le poste (inscription MDM, applications)", 60, 0),
         ("Poste", "Remettre le poste et configurer la MFA", 30, 1),
         ("Suivi", "Point de prise en main après une semaine", 15, 7)]),
    "Départ d'un utilisateur": (
        "Offboarding : accès coupés, données récupérées, matériel rendu.",
        [("Comptes", "Désactiver le compte et révoquer les sessions", 15, 0),
         ("Comptes", "Transférer la messagerie et les fichiers au responsable", 30, 0),
         ("Poste", "Récupérer le matériel et l'effacer (MDM)", 30, 1),
         ("Poste", "Mettre à jour l'inventaire et la Documentation permanente", 15, 1)]),
}


def creer(apps, schema_editor):
    ModeleProjet = apps.get_model("projets", "ModeleProjet")
    ModeleTache = apps.get_model("projets", "ModeleTache")
    for nom, (description, taches) in MODELES.items():
        modele, cree = ModeleProjet.objects.get_or_create(nom=nom, defaults={"description": description})
        if not cree:
            continue
        for i, (etape, titre, minutes, jours) in enumerate(taches, start=1):
            ModeleTache.objects.create(modele=modele, etape=etape, titre=titre, estimation_min=minutes,
                                       decalage_jours=jours, ordre=i)


class Migration(migrations.Migration):
    dependencies = [("projets", "0001_initial")]
    operations = [migrations.RunPython(creer, migrations.RunPython.noop)]
