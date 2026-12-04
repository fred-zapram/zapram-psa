"""Texte de départ d'une proposition commerciale.

Repris du modèle « Proposition commerciale.tex » (MODELES/LaTeX) et converti au Markdown
réduit du PSA : ## Titre, listes « - », **gras**, [[à compléter]] (surligné en jaune).
"""
from django.conf import settings
from django.utils.translation import gettext as _
from langues.services import en_langue_documents


@en_langue_documents
def texte_initial(devis):
    client = devis.opportunite.client
    nom = client.nom
    contexte = (
        (_("La société **%(nom)s**, [[activité, effectif, localisation]], a contacté %(PSA_SOCIETE_NOM)s [[sur recommandation de ...]] afin d'améliorer la gestion de son système d'information.") % {"nom": nom, "PSA_SOCIETE_NOM": settings.PSA_SOCIETE_NOM}))
    si_existant = _(
        "[[Gestion actuelle des terminaux (MDM ou non), outils de messagerie et de partage de fichiers, "
        "prestataires en place.]]\n\n"
        "Le parc informatique :\n\n"
        "- [[x]] PC\n- [[x]] Mac\n- [[x]] iPad\n- [[x]] iPhone\n\n"
        "## Réseau\n\n[[Accès internet, pare-feu, Wi-Fi, commutateurs.]]")
    besoins = _(
        "%(nom)s a sollicité %(societe)s afin de :\n\n"
        "- [[simplifier la gestion de la flotte]]\n"
        "- [[uniformiser la configuration des terminaux]]\n"
        "- [[mieux intégrer les nouveaux collaborateurs]]") % {"nom": nom, "societe": settings.PSA_SOCIETE_NOM}
    solution = _(
        "## Principe de fonctionnement\n\n[[Décrire la solution en quelques phrases.]]\n\n"
        "## Services en ligne et logiciels\n\n[[Messagerie, partage de fichiers, licences.]]\n\n"
        "## Gestion du système d'information\n\n[[MDM, Apple Business Manager, identités, sécurisation.]]\n\n"
        "## Sauvegardes\n\n[[Stratégie de sauvegarde.]]")
    mise_en_oeuvre = _(
        "1. [[Récupération des comptes d'administration et des licences]]\n"
        "2. [[Configuration des services]]\n"
        "3. [[Validation avec les appareils]]\n"
        "4. [[Déploiement]]")
    return {
        "titre": devis.objet or devis.opportunite.intitule,
        "contexte": contexte,
        "si_existant": si_existant,
        "besoins": besoins,
        "solution": solution,
        "mise_en_oeuvre": mise_en_oeuvre,
    }
