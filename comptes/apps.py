from django.apps import AppConfig
from django.utils.translation import gettext_lazy as _


class ComptesConfig(AppConfig):
    default_auto_field = "django.db.models.BigAutoField"
    name = "comptes"
    verbose_name = _("Comptes")

    def ready(self):
        from django.db.models.signals import post_migrate

        from . import checks  # noqa: F401 — enregistre les contrôles de configuration
        post_migrate.connect(creer_groupe_equipe, sender=self)


def creer_groupe_equipe(**kwargs):
    """Groupe « Équipe CRM » : tous les droits sur les données clients, rien sur les comptes."""
    from django.contrib.auth.models import Group, Permission
    groupe, _ = Group.objects.get_or_create(name="Équipe CRM")
    perms = Permission.objects.filter(content_type__app_label__in=["clients", "commercial"])
    groupe.permissions.set(perms)
