from django.urls import path

from catalogue import views as catalogue
from commercial import views as c

from . import views as v

urlpatterns = [
    path("", v.tableau_de_bord, name="accueil"),
    path("connexion/", v.Connexion.as_view(), name="connexion"),
    path("deconnexion/", v.deconnexion, name="deconnexion"),
    path("recherche/", v.recherche, name="recherche"),
    # Clients
    path("clients/", v.clients_liste, name="clients"),
    path("clients/nouveau/", v.client_formulaire, name="client_nouveau"),
    path("clients/annuaire/", v.client_annuaire, name="client_annuaire"),
    path("clients/<int:pk>/", v.client_fiche, name="client"),
    path("clients/<int:pk>/contacts/", v.client_contacts, name="client_contacts"),
    path("clients/<int:pk>/contacts/inviter/", v.client_contacts_inviter, name="client_contacts_inviter"),
    path("clients/<int:pk>/contacts/<int:contact_pk>/<slug:role>/", v.client_contact_role, name="client_contact_role"),
    path("clients/<int:pk>/actualiser/", v.client_actualiser, name="client_actualiser"),
    path("clients/<int:pk>/modifier/", v.client_formulaire, name="client_modifier"),
    path("clients/<int:pk>/note/", v.client_note, name="client_note"),
    path("clients/<int:pk>/note-privee/", v.client_note_privee, name="client_note_privee"),
    path("clients/<int:client_pk>/sites/nouveau/", v.site_formulaire, name="site_nouveau"),
    path("sites/<int:pk>/", v.site_formulaire, name="site_modifier"),
    # Contacts, contrats, déplacements
    path("contacts/", v.contacts_liste, name="contacts"),
    path("contacts/nouveau/", v.contact_formulaire, name="contact_nouveau"),
    path("contacts/<int:pk>/", v.contact_formulaire, name="contact_modifier"),
    path("contrats/", v.contrats_liste, name="contrats"),
    path("contrats/nouveau/", v.contrat_formulaire, name="contrat_nouveau"),
    path("contrats/<int:pk>/", v.contrat_formulaire, name="contrat_modifier"),
    path("deplacements/", v.deplacements, name="deplacements"),
    # Commercial
    path("pipeline/", c.pipeline, name="pipeline"),
    path("affaires/nouvelle/", c.affaire_formulaire, name="affaire_nouvelle"),
    path("affaires/<int:pk>/", c.affaire_fiche, name="affaire"),
    path("affaires/<int:pk>/modifier/", c.affaire_formulaire, name="affaire_modifier"),
    path("affaires/<int:pk>/etape/", c.deplacer, name="affaire_etape"),
    path("affaires/<int:pk>/perdue/", c.affaire_perdue, name="affaire_perdue"),
    path("affaires/<int:pk>/commercial/", c.affaire_commercial, name="affaire_commercial"),
    path("affaires/<int:affaire_pk>/proposition/", c.proposition_formulaire, name="proposition_nouvelle"),
    path("pistes/", c.pistes_liste, name="pistes"),
    path("pistes/nouvelle/", c.piste_formulaire, name="piste_nouvelle"),
    path("pistes/<int:pk>/", c.piste_fiche, name="piste"),
    path("pistes/<int:pk>/modifier/", c.piste_formulaire, name="piste_modifier"),
    path("pistes/<int:pk>/convertir/", c.piste_convertir, name="piste_convertir"),
    path("propositions/", c.propositions_liste, name="propositions"),
    path("propositions/<int:pk>/", c.proposition_fiche, name="proposition"),
    path("propositions/<int:pk>/modifier/", c.proposition_formulaire, name="proposition_modifier"),
    path("propositions/<int:pk>/statut/", c.proposition_statut, name="proposition_statut"),
    path("propositions/<int:pk>/nouvelle-version/", c.proposition_dupliquer, name="proposition_version"),
    path("propositions/<int:pk>/pdf/", c.proposition_pdf, name="proposition_pdf"),
    path("relances/", c.relances, name="relances"),
    path("relances/nouvelle/", c.action_formulaire, name="action_nouvelle"),
    path("relances/ajouter/", c.action_ajouter, name="action_ajouter"),
    path("relances/<int:pk>/", c.action_formulaire, name="action_modifier"),
    path("relances/<int:pk>/basculer/", c.action_basculer, name="action_basculer"),
    path("produits/", catalogue.catalogue, name="produits"),
]
