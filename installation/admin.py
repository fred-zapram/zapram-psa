from django.contrib import admin

from .models import Installation


@admin.register(Installation)
class InstallationAdmin(admin.ModelAdmin):
    list_display = ("__str__", "termine_le", "modifie_le", "modifie_par")
    readonly_fields = ("modifie_le", "modifie_par")
