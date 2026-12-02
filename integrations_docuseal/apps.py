from django.apps import AppConfig


class DocusealConfig(AppConfig):
    default_auto_field = "django.db.models.BigAutoField"
    name = "integrations_docuseal"
    verbose_name = "Sign (Docuseal)"

    def ready(self):
        from espace.templatetags.espace import ICONES
        ICONES.setdefault("signature", '<path d="M3 17c3-1 4-6 6-6s1 5 3 5 2-3 4-3 2 2 5 2"/><path d="M3 21h18"/>')
