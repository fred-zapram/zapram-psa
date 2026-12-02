from django.urls import path, re_path

from . import scim, views

urlpatterns = [
    path("clients/<int:pk>/source/", views.source, name="annuaires_source"),
    path("clients/<int:pk>/synchroniser/", views.synchroniser_client, name="annuaires_synchroniser"),
    path("clients/<int:pk>/tester/", views.tester_client, name="annuaires_tester"),
    path("clients/<int:pk>/jeton/", views.jeton, name="annuaires_jeton"),
    path("script-active-directory.ps1", views.script_ad, name="annuaires_script_ad"),
    # SCIM 2.0 (RFC 7643/7644) : appelé par l'IDP du client ou le script Active Directory, jeton par client.
    path("scim/v2/ServiceProviderConfig", scim.configuration, name="scim_configuration"),
    path("scim/v2/ResourceTypes", scim.types_ressources, name="scim_types"),
    path("scim/v2/Schemas", scim.schemas, name="scim_schemas"),
    path("scim/v2/Users", scim.utilisateurs, name="scim_utilisateurs"),
    path("scim/v2/Users/<uuid:uid>", scim.utilisateur, name="scim_utilisateur"),
    re_path(r"^scim/v2/Groups(?:/.*)?$", scim.groupes, name="scim_groupes"),
]
