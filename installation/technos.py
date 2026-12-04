"""Technologies retenues pour cette installation (étapes Identité, Proxy, Agenda, Fichiers).

    from installation.technos import choix
    if choix("fichiers") == "kdrive": ...

Renvoie le choix fait dans l'assistant, sinon ce que l'environnement laisse deviner (par exemple
« nextcloud » si NEXTCLOUD_URL est déclaré), sinon "".
"""
from django.db import DatabaseError

from .catalogue import QUESTIONS


def choix(question):
    from .models import Installation
    q = QUESTIONS[question]
    try:
        i = Installation.courante()
    except DatabaseError:
        i = None
    code = (i.technos.get(question) if i else "") or ""
    return code if q.par_code(code) else q.detecte()
