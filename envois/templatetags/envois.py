from django import template

register = template.Library()


@register.inclusion_tag("envois/_historique.html")
def envois_de(objet):
    """Panneau « Envois par e-mail » d'un devis ou d'une facture (rien s'il n'y en a pas)."""
    return {"envois": list(objet.envois.select_related("par")[:10])}


@register.simple_tag
def dernier_envoi(objet):
    return objet.envois.filter(statut="envoye").first()
