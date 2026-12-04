"""Balises du support : pastilles de statut et de priorité, échéance SLA, panneau client."""
from django import template
from django.utils import timezone
from django.utils.html import format_html

from ..models import Ticket, duree_lisible, forfait_actif, solde_forfait_minutes
from django.utils.formats import date_format
from django.utils.translation import gettext as _, gettext_lazy, ngettext

register = template.Library()

TON_STATUT = {"nouveau": "info", "ouvert": "marque-doux", "attente_client": "attention", "attente_tiers": "attention",
              "resolu": "ok", "ferme": "neutre"}
TON_PRIORITE = {1: "neutre", 2: "info", 3: "attention", 4: "alerte"}
# Libellés vus par le client sur le portail
STATUT_CLIENT = {"nouveau": gettext_lazy("Reçue"), "ouvert": gettext_lazy("En cours"), "attente_client": gettext_lazy("Votre réponse est attendue"),
                 "attente_tiers": gettext_lazy("En cours"), "resolu": gettext_lazy("Résolue"), "ferme": gettext_lazy("Close")}


@register.simple_tag
def statut(t, portail=False):
    libelle = STATUT_CLIENT[t.statut] if portail else t.get_statut_display()
    return format_html('<span class="pastille pastille--{}">{}</span>', TON_STATUT.get(t.statut, "neutre"), libelle)


@register.simple_tag
def priorite(t):
    return format_html('<span class="prio prio--{}" title="{}"><i></i>{}</span>',
                       TON_PRIORITE.get(t.priorite, "neutre"),
                       _("Priorité %(priorite)s") % {"priorite": t.get_priorite_display().lower()},
                       t.get_priorite_display())


@register.simple_tag
def echeance(t, etat=None):
    """Prochaine échéance SLA, colorée selon l'urgence."""
    etat = etat if etat is not None else t.etat_sla()
    if not etat:
        return format_html('<span class="discret">—</span>')
    if etat == "pause":
        return format_html('<span class="sla sla--pause" title="{}">{}</span>',
                           _("Le délai est suspendu"), _("en pause"))
    quand = t.prochaine_echeance
    ecart = quand - timezone.now()
    minutes = int(abs(ecart.total_seconds()) // 60)
    if minutes < 60:
        n, texte = minutes, ngettext("%(n)s min", "%(n)s min", minutes)
    elif minutes < 48 * 60:
        n, texte = minutes // 60, ngettext("%(n)s h", "%(n)s h", minutes // 60)
    else:
        n, texte = minutes // 1440, ngettext("%(n)s j", "%(n)s j", minutes // 1440)
    texte = texte % {"n": n}
    texte = (_("en retard de %(texte)s") % {"texte": texte}) if ecart.total_seconds() < 0 else (_("dans %(texte)s") % {"texte": texte})
    premiere = t.prochaine_echeance == t.premiere_reponse_due and not t.premiere_reponse_le
    date = date_format(timezone.localtime(quand), "SHORT_DATETIME_FORMAT")
    titre = (_("1re réponse attendue le %(date)s") if premiere else _("Résolution attendue le %(date)s")) % {"date": date}
    return format_html('<span class="sla sla--{}" title="{}">{}</span>', etat, titre, texte)


@register.filter
def minutes(valeur):
    return duree_lisible(valeur or 0)


@register.inclusion_tag("support/_panneau_client.html")
def support_client(client):
    """Panneau « Support » de la fiche client : tickets récents et forfait d'heures."""
    f = forfait_actif(client)
    return {"client": client,
            "tickets": client.tickets.select_related("assigne").order_by("-numero")[:6],
            "ouverts": client.tickets.exclude(statut__in=Ticket.STATUTS_TERMINES).count(),
            "forfait": f, "solde": duree_lisible(solde_forfait_minutes(f)) if f else None}


TON_PROBLEME = {"ouvert": "attention", "erreur_connue": "info", "resolu": "ok"}


@register.simple_tag
def statut_probleme(p):
    return format_html('<span class="pastille pastille--{}">{}</span>', TON_PROBLEME.get(p.statut, "neutre"),
                       p.get_statut_display())
