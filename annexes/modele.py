"""Texte de départ d'une proposition commerciale.

Repris du modèle « Proposition commerciale.tex » (MODELES/LaTeX) et converti au Markdown
réduit du PSA : ## Titre, listes « - », **gras**, [[à compléter]] (surligné en jaune).
"""
from django.conf import settings


def texte_initial(devis):
    client = devis.opportunite.client
    nom = client.nom
    contexte = (
        f"La société **{nom}**, [[activité, effectif, localisation]], a contacté {settings.PSA_SOCIETE_NOM} "
        f"[[sur recommandation de ...]] afin d'améliorer la gestion de son système d'information.")
    si_existant = (
        "[[Gestion actuelle des terminaux (MDM ou non), outils de messagerie et de partage de fichiers, "
        "prestataires en place.]]\n\n"
        "Le parc informatique :\n\n"
        "- [[x]] PC\n- [[x]] Mac\n- [[x]] iPad\n- [[x]] iPhone\n\n"
        "## Réseau\n\n[[Accès internet, pare-feu, Wi-Fi, commutateurs.]]")
    besoins = (
        f"{nom} a sollicité {settings.PSA_SOCIETE_NOM} afin de :\n\n"
        "- [[simplifier la gestion de la flotte]]\n"
        "- [[uniformiser la configuration des terminaux]]\n"
        "- [[mieux intégrer les nouveaux collaborateurs]]")
    solution = (
        "## Principe de fonctionnement\n\n[[Décrire la solution en quelques phrases.]]\n\n"
        "## Services en ligne et logiciels\n\n[[Messagerie, partage de fichiers, licences.]]\n\n"
        "## Gestion du système d'information\n\n[[MDM, Apple Business Manager, identités, sécurisation.]]\n\n"
        "## Sauvegardes\n\n[[Stratégie de sauvegarde.]]")
    mise_en_oeuvre = (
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
