from django import template

from integrations.registre import actif

register = template.Library()


@register.inclusion_tag("integrations_docuseal/_devis.html", takes_context=True)
def signature_devis(context, prop):
    """Bloc « Signature électronique » de la page du devis (connecteur Sign activé)."""
    if actif("docuseal") is None:
        return {"actif": False}
    from ..models import Signature
    return {"actif": True, "prop": prop, "sig": Signature.objects.filter(proposition=prop).first(),
            "csrf_token": context.get("csrf_token"), "request": context.get("request")}
