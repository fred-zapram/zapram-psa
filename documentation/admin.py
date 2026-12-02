from django.contrib import admin

from .models import AccesSecret, Documentation, Section


class SectionEnLigne(admin.TabularInline):
    model = Section
    extra = 0
    fields = ["ordre", "cle", "partie", "chapitre", "titre"]


@admin.register(Documentation)
class DocumentationAdmin(admin.ModelAdmin):
    list_display = ["client", "tlp", "coffre_1password", "modifie_le"]
    inlines = [SectionEnLigne]


@admin.register(AccesSecret)
class AccesSecretAdmin(admin.ModelAdmin):
    list_display = ["date", "client", "cle", "action", "utilisateur", "adresse_ip"]
    list_filter = ["action"]

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False
