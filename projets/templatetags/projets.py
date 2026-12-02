from django import template
from django.apps import apps
from django.utils.safestring import mark_safe

from projets.models import duree_lisible

register = template.Library()


@register.filter
def duree(minutes):
    """90 → « 1 h 30 »."""
    return duree_lisible(minutes)


@register.simple_tag(takes_context=True)
def chrono_tache(context, tache):
    """Panneau du chrono (app `chrono`) s'il est installé ; rien sinon."""
    if not apps.is_installed("chrono"):
        return ""
    try:
        gabarit = template.engines["django"].from_string("{% load chrono %}{% chrono_panneau objet %}")
    except template.TemplateSyntaxError:
        return ""
    return mark_safe(gabarit.render({**context.flatten(), "objet": tache}, context.get("request")))
