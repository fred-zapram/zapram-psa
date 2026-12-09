"""Données de départ créées par les migrations (étapes du pipeline, SLA, catégories et réponses
types du support, modèles de projets, articles du tarif horaire), dans la langue de l'installation.

Les migrations les créent en français. Quand l'assistant d'installation change la langue,
`adapter(langue)` renomme celles qui n'ont pas été modifiées : une ligne dont le texte n'est plus
exactement celui de départ (dans aucune langue) est laissée telle quelle.
"""

from django.apps import apps
from django.utils import translation
from django.utils.translation import gettext, gettext_noop as _

from .catalogue import LANGUES

ETAPES = [
    _('Découverte'),
    _('Qualification'),
    _('Proposition envoyée'),
    _('Négociation'),
    _('Gagnée'),
    _('Perdue'),
]

SLA = [
    _('Urgente : 1 h / 4 h'),
    _('Haute : 2 h / 1 jour'),
    _('Normale : 4 h / 2 jours'),
    _('Basse : 1 jour / 5 jours'),
]

CATEGORIES = [
    _('Postes de travail'),
    _('Ordinateur lent'),
    _('Panne matérielle'),
    _('Installation'),
    _('Comptes et mots de passe'),
    _('Messagerie'),
    _('Envoi et réception'),
    _('Agenda et contacts'),
    _('Internet et réseau'),
    _('Wi-Fi'),
    _('Box et routeur'),
    _('Imprimantes et scanners'),
    _('Sauvegarde et fichiers'),
    _('Nextcloud'),
    _('Restauration'),
    _('Sécurité'),
    _('Virus, piratage'),
    _('Mail suspect'),
    _('Logiciels'),
    _('Téléphones et tablettes'),
    _('Conseil et achat'),
]

REGLE_PIRATAGE = {
    "nom": _("Piratage ou rançongiciel : urgent"),
    # Mots cherchés dans les tickets entrants, dans la langue de l'installation.
    "si_mots": _("virus, rançon, ranson, piraté, pirate, hacké, chiffré, cryptolocker, arnaque"),
    "etiquette": _("sécurité"),
}

REPONSES = [
    (_('Accusé de prise en charge'),
     _('Bonjour {prenom},\n\nJe prends en charge votre demande {ticket} et reviens vers vous très vite.\n\nBien cordialement,\nL\'équipe support')),
    (_('Prise de main à distance'),
     _('Bonjour {prenom},\n\nPour regarder cela ensemble, je vous propose une prise de main à distance. Pouvez-vous me donner un créneau qui vous arrange ?\n\nBien cordialement,\nL\'équipe support')),
    (_('Demande de précisions'),
     _("Bonjour {prenom},\n\nPour avancer, pourriez-vous m'indiquer :\n- depuis quand le problème se produit ;\n- sur quel appareil ;\n- le message d'erreur exact (une capture d'écran est idéale).\n\nBien cordialement,\nL'équipe support")),
    (_('Résolu, à confirmer'),
     _('Bonjour {prenom},\n\nLe problème devrait être réglé. Pouvez-vous me confirmer que tout fonctionne de votre côté ?\n\nVous pouvez suivre et noter cette demande sur {portail}.\n\nBien cordialement,\nL\'équipe support')),
]

MODELES_PROJETS = [
    (_('Installation réseau UniFi'), _('Du relevé sur site à la recette : passerelle, switchs, bornes Wi-Fi.')),
    (_("Arrivée d'un utilisateur"), _('Onboarding : compte, poste, accès, prise en main.')),
    (_("Départ d'un utilisateur"), _('Offboarding : accès coupés, données récupérées, matériel rendu.')),
]

ETAPES_TACHES = [
    _('Préparation'),
    _('Installation'),
    _('Recette'),
    _('Comptes'),
    _('Poste'),
    _('Suivi'),
]

TACHES = [
    _("Relevé du site et plan d'implantation"),
    _('Commander et réceptionner le matériel'),
    _('Préconfigurer la console UniFi (réseaux, VLAN, Wi-Fi)'),
    _('Poser et brasser les équipements'),
    _('Mettre à jour les firmwares, adopter les équipements'),
    _('Tester la couverture Wi-Fi et les débits'),
    _('Mettre à jour la Documentation permanente du client'),
    _('Faire signer le procès-verbal de recette'),
    _('Créer le compte (messagerie, Authentik, annuaire)'),
    _('Ouvrir les accès aux applications et dossiers partagés'),
    _('Préparer le poste (inscription MDM, applications)'),
    _('Remettre le poste et configurer la MFA'),
    _('Point de prise en main après une semaine'),
    _('Désactiver le compte et révoquer les sessions'),
    _('Transférer la messagerie et les fichiers au responsable'),
    _("Récupérer le matériel et l'effacer (MDM)"),
    _("Mettre à jour l'inventaire et la Documentation permanente"),
]

ARTICLES = {  # référence -> libellé, description
    'SUPPORT-DISTANCE': (_('Assistance informatique à distance'),
                        _("Temps passé sur les tickets, au quart d'heure entamé. Tarif des tickets facturés au mois.")),
    'SUPPORT-SUR-PLACE': (_('Intervention informatique sur place'),
                         _('Temps passé sur place, une heure minimum, déplacement en plus. Tarif des tickets facturés au mois.')),
}


def _versions(texte):
    """Le texte de départ dans chaque langue proposée (français compris)."""
    versions = set()
    for langue in LANGUES:
        with translation.override(langue.code):
            versions.add(gettext(texte))
    return versions


def _renommer(modele, champ, textes, langue, filtre=None):
    """Remplace, dans `champ`, chaque texte de départ resté intact par sa version dans `langue`."""
    Modele = apps.get_model(modele)
    n = 0
    for texte in textes:
        with translation.override(langue):
            cible = gettext(texte)
        lignes = Modele.objects.filter(**{f"{champ}__in": _versions(texte) - {cible}}, **(filtre or {}))
        n += lignes.update(**{champ: cible})
    return n


def adapter(langue):
    """Met les données de départ encore intactes dans `langue`. Renvoie le nombre de textes changés."""
    n = _renommer("commercial.Etape", "nom", ETAPES, langue)
    n += _renommer("support.PolitiqueSLA", "nom", SLA, langue)
    n += _renommer("support.Categorie", "nom", CATEGORIES, langue)
    for champ, texte in REGLE_PIRATAGE.items():
        n += _renommer("support.RegleAutomatique", champ, [texte], langue)
    for titre, texte in REPONSES:
        n += _renommer("support.ReponseType", "texte", [texte], langue, {"titre__in": _versions(titre)})
        n += _renommer("support.ReponseType", "titre", [titre], langue)
    for nom, description in MODELES_PROJETS:
        n += _renommer("projets.ModeleProjet", "description", [description], langue, {"nom__in": _versions(nom)})
        n += _renommer("projets.ModeleProjet", "nom", [nom], langue)
    n += _renommer("projets.ModeleTache", "etape", ETAPES_TACHES, langue)
    n += _renommer("projets.ModeleTache", "titre", TACHES, langue)
    for reference, (libelle, description) in ARTICLES.items():
        n += _renommer("catalogue.Article", "libelle", [libelle], langue, {"reference": reference})
        n += _renommer("catalogue.Article", "description", [description], langue, {"reference": reference})
    return n
