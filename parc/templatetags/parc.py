from django import template

from clients.models import Contrat

from ..models import Appareil, perimetre_de
from ..services import compteurs, non_couverts

register = template.Library()


@register.inclusion_tag("parc/_panneau_client.html", takes_context=True)
def parc_panneau(context, client):
    actifs = list(Appareil.objects.filter(client=client, retire_le__isnull=True))
    libelles = dict(Appareil.Type.choices)
    par_type = {}
    for a in actifs:
        par_type[a.type] = par_type.get(a.type, 0) + 1
    return {"client": client, "nb": len(actifs), "request": context.get("request"),
            "modules": context.get("modules", ()),
            "par_type": [(libelles[t], par_type[t]) for t in libelles if t in par_type],
            "sans_contact": sum(1 for a in actifs if not a.contact_id and (a.utilisateur or a.utilisateur_email)),
            "non_couverts": len(non_couverts(client)) if actifs and a_un_contrat_msp(client) else 0}


def a_un_contrat_msp(client):
    return any(c.en_cours() for c in Contrat.objects.filter(client=client, perimetre__isnull=False))


@register.simple_tag
def perimetre_resume(contrat):
    """Compteurs du contrat MSP, ou None si le contrat n'a pas de périmètre."""
    return compteurs(contrat) if perimetre_de(contrat) else None


@register.filter
def icone_appareil(type_):
    return {"ordinateur": "ordinateur", "mobile": "telephone", "tablette": "ordinateur", "serveur": "ordinateur",
            "reseau": "lieu", "imprimante": "imprimer"}.get(type_, "autre")
