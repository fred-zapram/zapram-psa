"""Reprise des notes internes déjà écrites dans le fil des tickets : elles forment la note privée unique.

Chaque note interne devient une entrée « ▸ date · auteur » de la note privée du ticket, dans l'ordre
chronologique. Les messages d'origine restent dans le fil (pièces jointes, temps et traçabilité) :
rien n'est effacé. Le premier message d'un ticket ouvert par téléphone (sa description) n'est pas repris.
"""
from django.conf import settings
from django.db import migrations
from django.utils import timezone
from django.utils import translation
from django.utils.formats import date_format


def _nom(u):
    if u is None:
        return settings.PSA_SOCIETE_NOM
    return f"{u.first_name} {u.last_name}".strip() or u.username


def reprendre(apps, schema_editor):
    # La commande migrate coupe les traductions : les dates suivent la langue de l'installation.
    with translation.override(settings.LANGUAGE_CODE):
        _reprendre(apps)


def _reprendre(apps):
    Message = apps.get_model("support", "Message")
    NotePrivee = apps.get_model("support", "NotePrivee")
    Version = apps.get_model("support", "VersionNotePrivee")
    notes = (Message.objects.filter(type="note").select_related("auteur")
             .order_by("ticket_id", "cree_le", "id"))
    premiers = {}
    par_ticket = {}
    for m in notes.iterator():
        if m.ticket_id not in premiers:
            premiers[m.ticket_id] = (Message.objects.filter(ticket_id=m.ticket_id)
                                     .order_by("cree_le", "id").values_list("id", flat=True).first())
        if m.id == premiers[m.ticket_id] or not (m.texte or "").strip():
            continue
        par_ticket.setdefault(m.ticket_id, []).append(m)
    for ticket_id, messages in par_ticket.items():
        if NotePrivee.objects.filter(ticket_id=ticket_id).exists():
            continue
        entrees = [f"▸ {date_format(timezone.localtime(m.cree_le), 'SHORT_DATETIME_FORMAT')} · {_nom(m.auteur)}\n"
                   f"{m.texte.strip()}" for m in messages]
        dernier = messages[-1]
        note = NotePrivee.objects.create(ticket_id=ticket_id, texte="\n\n".join(entrees),
                                         modifie_le=dernier.cree_le, modifie_par=dernier.auteur)
        Version.objects.create(note=note, texte=note.texte, auteur=dernier.auteur, cree_le=dernier.cree_le)


class Migration(migrations.Migration):

    dependencies = [("support", "0009_note_privee")]

    operations = [migrations.RunPython(reprendre, migrations.RunPython.noop)]
