from django.apps import AppConfig


class AchatsConfig(AppConfig):
    default_auto_field = "django.db.models.BigAutoField"
    name = "achats"
    verbose_name = "Achats et stock"

    def ready(self):
        from espace.templatetags.espace import ICONES

        ICONES.update({
            "achats": '<path d="M3 4h2l2.4 11.2a1.5 1.5 0 0 0 1.5 1.2h8.6a1.5 1.5 0 0 0 1.5-1.1L21 8H6.2"/>'
                      '<circle cx="9.5" cy="20" r="1.3"/><circle cx="17" cy="20" r="1.3"/>',
            "stock": '<path d="M3 8.5 12 4l9 4.5v11H3z"/><path d="M7 19.5v-7h10v7M7 15.5h10"/>',
            "fournisseur": '<path d="M3 21V9l6-4v4l6-4v4l6-4v16z"/><path d="M7 17h2M11 17h2M15 17h2"/>',
            "livraison": '<path d="M3 6h11v10H3z"/><path d="M14 9h4l3 3.5V16h-7"/>'
                         '<circle cx="7" cy="17.5" r="1.8"/><circle cx="17" cy="17.5" r="1.8"/>',
            "serie": '<path d="M4 6v12M7 6v12M10 6v12M14 6v12M16 6v12M20 6v12"/>',
        })
