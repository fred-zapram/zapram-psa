"""Signaux du module commercial, pour les modules qui se branchent sur les devis.

- ``devis_signe`` : envoyé quand un devis vient d'être signé électroniquement (Sign / Docuseal),
  APRÈS son passage au statut « acceptée » et celui de l'affaire à l'étape gagnée.
  Arguments : ``proposition`` (commercial.Proposition) et ``signature`` (integrations_docuseal.Signature).
  Une acceptation à la main (bouton « Accepté ») n'envoie pas ce signal : pour réagir aux deux,
  écouter post_save sur Proposition (statut == "acceptee").

- ``collecter_annexes`` : envoyé au moment de préparer le PDF à signer. Chaque receiver renvoie une
  liste de tuples ``(nom_fichier, octets_pdf)`` ajoutés après le devis, dans l'ordre reçu.
  Argument : ``proposition``.

Exemple :

    from commercial.signaux import collecter_annexes

    @receiver(collecter_annexes)
    def mes_annexes(sender, proposition, **kwargs):
        return [("Schéma réseau.pdf", octets)]
"""
from django.dispatch import Signal

devis_signe = Signal()
collecter_annexes = Signal()
