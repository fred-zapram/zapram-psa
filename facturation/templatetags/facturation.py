from django import template

register = template.Library()


@register.inclusion_tag("facturation/_devis.html", takes_context=True)
def facturation_devis(context, prop):
    """Bandeau « Facturation » d'un devis accepté : échéancier, factures, reste à facturer."""
    if prop.statut != "acceptee":
        return {"montrer": False}
    from ..models import Echeancier
    e = Echeancier.objects.filter(proposition=prop).first()
    return {"montrer": True, "prop": prop, "e": e, "csrf_token": context.get("csrf_token"),
            "factures": list(e.factures.exclude(statut="annulee").prefetch_related("lignes")[:12]) if e else []}
