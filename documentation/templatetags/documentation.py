"""Panneau « Documentation » de la fiche client."""
from django import template
from django.template.loader import render_to_string

register = template.Library()


@register.simple_tag(takes_context=True)
def documentation_client(context, client):
    try:
        doc = client.documentation
    except Exception:  # noqa: BLE001 (pas encore de documentation)
        doc = None
    return render_to_string("documentation/_panneau_client.html", {
        "client": client, "doc": doc, "avancement": doc.avancement() if doc else None}, context.request)
