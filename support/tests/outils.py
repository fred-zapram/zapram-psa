from datetime import datetime
from zoneinfo import ZoneInfo

from django.contrib.auth.models import User

from clients.models import Client, Contact, Site

PARIS = ZoneInfo("Europe/Paris")


def paris(*args):
    return datetime(*args, tzinfo=PARIS)


def donnees():
    camille = User.objects.create_user("camille", email="camille@exemple.fr", password="x", is_staff=True)
    # Le module Support est réservé au groupe Authentik « IT » (droits.modules).
    from droits.models import GroupeAuthentik
    GroupeAuthentik.objects.get_or_create(nom="IT")[0].membres.add(camille)
    pro = Client.objects.create(nom="Menuiserie Duval", statut="client")
    part = Client.objects.create(nom="MARTIN Paul", type="part", statut="client")
    sophie = Contact.objects.create(nom="Duval", prenom="Sophie", email="sophie@duval.fr")
    sophie.clients.add(pro)
    paul = Contact.objects.create(nom="Martin", prenom="Paul", email="paul@martin.fr")
    paul.clients.add(part)
    Site.objects.create(client=part, commune="Die", distance_ar_km=30, montagne=True)
    return camille, pro, part, sophie, paul
