"""Panneaux des connecteurs sur la fiche client et sur la fiche ticket."""
import logging

from django.template.loader import render_to_string

from .registre import actifs

log = logging.getLogger("integrations")


def _panneaux(request, attribut, contexte_de, objet, nom):
    """HTML des panneaux des connecteurs actifs que ce compte peut voir, dans l'ordre du registre."""
    panneaux = []
    for c in actifs():
        gabarit = getattr(c, attribut)
        if not gabarit:
            continue
        if not (request.user.is_superuser or c.module is None or c.module in request.modules):
            continue
        try:
            contexte = contexte_de(c)
            if contexte is None:
                continue
            contexte = {nom: objet, "connecteur": c, **contexte}
            panneaux.append({"connecteur": c, "html": render_to_string(gabarit, contexte, request)})
        except Exception:  # noqa: BLE001 : un connecteur en panne ne doit pas casser la fiche
            log.exception("Panneau %s sur la fiche %s %s", c.code, nom, objet.pk)
            panneaux.append({"connecteur": c, "html": "", "erreur": True})
    return panneaux


def panneaux_client(client, request):
    return _panneaux(request, "panneau_client", lambda c: c.contexte_client(client, request), client, "client")


def panneaux_ticket(ticket, request):
    return _panneaux(request, "panneau_ticket", lambda c: c.contexte_ticket(ticket, request), ticket, "t")
