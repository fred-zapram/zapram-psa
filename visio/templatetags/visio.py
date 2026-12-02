from django import template

from .. import outils

register = template.Library()


@register.inclusion_tag("visio/_rdv.html", takes_context=True)
def visio_rdv(context, rdv, a_venir=True):
    """Lien de visio d'un rendez-vous, ou bouton pour en créer un (si un outil de visio est activé)."""
    return {"r": rdv, "visio": rdv.visios.first(), "outils": outils.actifs(), "a_venir": a_venir,
            "csrf_token": context.get("csrf_token")}
