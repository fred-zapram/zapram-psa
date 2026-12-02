from django import template

from integrations.registre import actif

register = template.Library()


@register.inclusion_tag("integrations_pennylane/_proposition.html", takes_context=True)
def pennylane_proposition(context, prop):
    """Bouton « Créer le devis dans Pennylane » ou lien vers le devis déjà créé (connecteur activé)."""
    c = actif("pennylane")
    if c is None:
        return {"actif": False}
    return {"actif": True, "prop": prop, "csrf_token": context.get("csrf_token"), "request": context.get("request"),
            "devis": prop.documents_pennylane.filter(genre="devis").first()}
