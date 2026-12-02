from django import template

from chrono import cibles, services

register = template.Library()


@register.inclusion_tag("chrono/_panneau.html", takes_context=True)
def chrono_panneau(context, objet):
    """Chrono d'une fiche : invitation à le lancer, ou affichage qui défile et boutons."""
    request = context["request"]
    cible = cibles.pour(objet)
    chrono = services.chrono_de(request.user, objet) if cible else None
    ailleurs = None
    if not chrono:
        ailleurs = next((c for c in context.get("mes_chronos", ()) if c.en_marche), None)
    return {
        "request": request, "csrf_token": context.get("csrf_token"), "cible": cible, "objet": objet,
        "chrono": chrono, "cle": cibles.cle_objet(objet), "ailleurs": ailleurs,
        "invitation": bool(cible and not chrono and cible.invitation(objet)),
        "formulaire": cible.formulaire() if cible and cible.formulaire and chrono else None,
        "suivant": request.get_full_path(),
    }


@register.filter
def secondes(chrono):
    return chrono.secondes()
