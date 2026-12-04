"""Installation d'exemple utilisée par la suite de tests (python manage.py test).

Les réglages n'ont plus de valeurs par défaut propres à une société : les tests déclarent ici
l'installation qu'ils décrivent, comme le ferait un fichier .env. Une variable déjà présente
dans l'environnement garde la priorité.
"""
ENV = {
    "PSA_SOCIETE_NOM": "Exemple",
    "PSA_THEME": "neutre",
    # L'assistant de premier lancement a ses propres tests (installation/tests).
    "PSA_ASSISTANT": "0",
    "DJANGO_ALLOWED_HOSTS": "app.exemple.fr,support.exemple.fr",
    "OIDC_AUTHENTIK_URL": "https://idp.exemple.fr/application/o/crm/",
    "PSA_GROUPES_ANCIENS": "CRM - utilisateurs,CRM - administrateurs",
    "EMAIL_HOST": "mail.exemple.fr",
    "DEFAULT_FROM_EMAIL": "Zapram PSA <commercial@exemple.fr>",
    "ENVOIS_EMAIL": "commercial@exemple.fr",
    "NEXTCLOUD_RACINE_CLIENTS": "EXEMPLE/CLIENTS",
    "NEXTCLOUD_AGENDA": "personal_shared_by_camille",
    "DEVIS_EMETTEUR_LIGNES": "26000 Valence|commercial@exemple.fr|exemple.fr",
    "DOCUSEAL_URL": "https://sign.exemple.fr",
    "CALDIY_URL": "https://cal.exemple.fr",
    "CALDIY_TYPE_RDV": "camillemartin",
    "SUPPORT_HOTE_PORTAIL": "support.exemple.fr",
    "SUPPORT_EMAIL": "support@exemple.fr",
    "SUPPORT_NOTIFIER": "commercial@exemple.fr",
    "SUPPORT_PREFIXES_ANCIENS": "ZAP",
    "DEPLACEMENT_DEPART": "la mairie de Valence",
}
