"""Réglages de départ, modifiables dans l'admin : SLA, catégories, règles, réponses types."""
from django.db import migrations

SLA = [  # priorité, nom, 1re réponse (h ouvrées), résolution (h ouvrées)
    (4, "Urgente : 1 h / 4 h", 1, 4),
    (3, "Haute : 2 h / 1 jour", 2, 9),
    (2, "Normale : 4 h / 2 jours", 4, 18),
    (1, "Basse : 1 jour / 5 jours", 9, 45),
]
CATEGORIES = {
    "Postes de travail": ["Ordinateur lent", "Panne matérielle", "Installation"],
    "Comptes et mots de passe": [],
    "Messagerie": ["Envoi et réception", "Agenda et contacts"],
    "Internet et réseau": ["Wi-Fi", "Box et routeur"],
    "Imprimantes et scanners": [],
    "Sauvegarde et fichiers": ["Nextcloud", "Restauration"],
    "Sécurité": ["Virus, piratage", "Mail suspect"],
    "Logiciels": [],
    "Téléphones et tablettes": [],
    "Conseil et achat": [],
}
REPONSES = [
    ("Accusé de prise en charge", "Bonjour {prenom},\n\nJe prends en charge votre demande {ticket} et reviens vers vous très vite.\n\nBien cordialement,\nL'équipe support"),
    ("Prise de main à distance", "Bonjour {prenom},\n\nPour regarder cela ensemble, je vous propose une prise de main à distance. Pouvez-vous me donner un créneau qui vous arrange ?\n\nBien cordialement,\nL'équipe support"),
    ("Demande de précisions", "Bonjour {prenom},\n\nPour avancer, pourriez-vous m'indiquer :\n- depuis quand le problème se produit ;\n- sur quel appareil ;\n- le message d'erreur exact (une capture d'écran est idéale).\n\nBien cordialement,\nL'équipe support"),
    ("Résolu, à confirmer", "Bonjour {prenom},\n\nLe problème devrait être réglé. Pouvez-vous me confirmer que tout fonctionne de votre côté ?\n\nVous pouvez suivre et noter cette demande sur {portail}.\n\nBien cordialement,\nL'équipe support"),
]


def creer(apps, schema_editor):
    PolitiqueSLA = apps.get_model("support", "PolitiqueSLA")
    Categorie = apps.get_model("support", "Categorie")
    RegleAutomatique = apps.get_model("support", "RegleAutomatique")
    ReponseType = apps.get_model("support", "ReponseType")
    for prio, nom, rep, res in SLA:
        PolitiqueSLA.objects.get_or_create(priorite=prio, type_client="", defaults={
            "nom": nom, "premiere_reponse_heures": rep, "resolution_heures": res})
    securite = None
    for i, (nom, sous) in enumerate(CATEGORIES.items()):
        parent, _ = Categorie.objects.get_or_create(nom=nom, parent=None, defaults={"ordre": i})
        if nom == "Sécurité":
            securite = parent
        for j, s in enumerate(sous):
            Categorie.objects.get_or_create(nom=s, parent=parent, defaults={"ordre": j})
    RegleAutomatique.objects.get_or_create(nom="Piratage ou rançongiciel : urgent", defaults={
        "si_mots": "virus, rançon, ranson, piraté, pirate, hacké, chiffré, cryptolocker, arnaque",
        "priorite": 4, "categorie": securite, "etiquette": "sécurité"})
    for titre, texte in REPONSES:
        ReponseType.objects.get_or_create(titre=titre, defaults={"texte": texte})


class Migration(migrations.Migration):
    dependencies = [("support", "0001_initial")]
    operations = [migrations.RunPython(creer, migrations.RunPython.noop)]
