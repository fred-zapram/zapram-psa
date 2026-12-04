from django.urls import include, path

from . import views as v
from . import views_problemes as vp

urlpatterns = [
    path("", v.tickets, name="tickets"),
    path("nouveau/", v.ticket_nouveau, name="ticket_nouveau"),
    path("<int:numero>/", v.ticket, name="ticket"),
    path("<int:numero>/modifier/", v.ticket_modifier, name="ticket_modifier"),
    path("<int:numero>/proprietes/", v.ticket_proprietes, name="ticket_proprietes"),
    path("<int:numero>/note-privee/", v.ticket_note_privee, name="ticket_note_privee"),
    path("<int:numero>/temps/", v.ticket_temps, name="ticket_temps"),
    path("<int:numero>/equipe/", v.ticket_intervenants, name="ticket_intervenants"),
    path("<int:numero>/escalader/", v.ticket_escalader, name="ticket_escalader"),
    path("<int:numero>/niveau-1/", v.ticket_niveau1, name="ticket_niveau1"),
    path("<int:numero>/commercial/", v.ticket_commercial, name="ticket_commercial"),
    path("<int:numero>/lier/", v.ticket_lier, name="ticket_lier"),
    path("temps/<int:pk>/supprimer/", v.temps_supprimer, name="temps_supprimer"),
    path("fichiers/<int:pk>/", v.piece_jointe, name="piece_jointe"),
    path("contacts/<int:pk>/inviter/", v.contact_inviter, name="contact_inviter"),
    path("contacts/<int:pk>/portail/", v.contact_portail, name="contact_portail"),
    path("mon-agenda/", v.mon_agenda, name="mon_agenda"),
    path("aide/", v.articles, name="articles"),
    path("aide/nouveau/", v.article_formulaire, name="article_nouveau"),
    path("aide/<int:pk>/", v.article_formulaire, name="article_modifier"),
    path("rapports/", v.rapports, name="rapports_support"),
    path("<int:numero>/probleme/", vp.ticket_probleme, name="ticket_probleme"),
    path("postes/", include("prise_en_main.urls")),
    path("visio/", include("visio.urls")),
    path("problemes/", vp.problemes, name="problemes"),
    path("problemes/nouveau/", vp.probleme_nouveau, name="probleme_nouveau"),
    path("problemes/<int:numero>/", vp.probleme, name="probleme"),
    path("problemes/<int:numero>/rattacher/", vp.probleme_rattacher, name="probleme_rattacher"),
    path("problemes/<int:numero>/detacher/<int:ticket>/", vp.probleme_detacher, name="probleme_detacher"),
    path("problemes/<int:numero>/resoudre/", vp.probleme_resoudre, name="probleme_resoudre"),
    path("problemes/<int:numero>/rouvrir/", vp.probleme_rouvrir, name="probleme_rouvrir"),
]
