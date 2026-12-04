from django.apps import AppConfig
from django.utils.translation import gettext_lazy as _


class SupportConfig(AppConfig):
    default_auto_field = "django.db.models.BigAutoField"
    name = "support"
    verbose_name = _("Support")

    def ready(self):
        from django.db.models.signals import post_migrate, pre_save

        from clients.models import Contrat
        post_migrate.connect(droits_equipe, sender=self)
        ajouter_icones()
        pre_save.connect(fin_forfait, sender=Contrat, dispatch_uid="support_fin_forfait")
        from .chrono import inscrire
        inscrire()


def droits_equipe(**kwargs):
    """L'« Équipe CRM » travaille aussi sur le support (« comptes » ne lui donne que « clients »)."""
    from django.contrib.auth.models import Group, Permission
    groupe, _ = Group.objects.get_or_create(name="Équipe CRM")
    groupe.permissions.add(*Permission.objects.filter(content_type__app_label="support"))


def fin_forfait(sender, instance, **kwargs):
    """Un forfait d'heures prépayé sans date de fin vaut un an."""
    from .models import fin_forfait_par_defaut
    if instance.type == sender.Type.HEURES and instance.debut and not instance.fin:
        instance.fin = fin_forfait_par_defaut(instance.debut)


def ajouter_icones():
    """Icônes du support, au trait comme celles de l'espace de travail."""
    from espace.templatetags.espace import ICONES
    ICONES.update({
        "support": '<path d="M4 13a8 8 0 0 1 16 0"/><rect x="2.5" y="13" width="4" height="6" rx="1.5"/>'
                   '<rect x="17.5" y="13" width="4" height="6" rx="1.5"/><path d="M20 19a3 3 0 0 1-3 3h-3"/>',
        "aide": '<circle cx="12" cy="12" r="9"/><path d="M9.5 9.5a2.5 2.5 0 1 1 3.5 2.3c-.7.3-1 .9-1 1.7"/>'
                '<path d="M12 17h.01"/>',
        "rapports": '<path d="M4 20V10M10 20V4M16 20v-7M22 20H2"/>',
        "note": '<path d="M5 3h10l4 4v14H5z"/><path d="M9 12h6M9 16h4"/>',
        "trombone": '<path d="m20 11-8.5 8.5a5 5 0 0 1-7-7L13 4a3.5 3.5 0 0 1 5 5l-8.5 8.5a2 2 0 0 1-3-3L14 7"/>',
        "horloge": '<circle cx="12" cy="12" r="9"/><path d="M12 7v5l3 2"/>',
        "lien": '<path d="M10 14a4 4 0 0 0 5.7 0l3-3a4 4 0 0 0-5.7-5.7l-1 1"/>'
                '<path d="M14 10a4 4 0 0 0-5.7 0l-3 3a4 4 0 0 0 5.7 5.7l1-1"/>',
        "envoyer": '<path d="M21 3 10 14"/><path d="M21 3l-7 18-4-7-7-4z"/>',
        # Problème : une cause commune au centre, reliée aux incidents
        "probleme": '<circle cx="12" cy="12" r="3"/><circle cx="5" cy="5" r="2"/><circle cx="19" cy="5" r="2"/>'
                    '<circle cx="5" cy="19" r="2"/><circle cx="19" cy="19" r="2"/>'
                    '<path d="M6.5 6.5 9.8 9.8M17.5 6.5l-3.3 3.3M6.5 17.5l3.3-3.3M17.5 17.5l-3.3-3.3"/>',
    })
