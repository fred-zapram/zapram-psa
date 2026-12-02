from django.contrib import admin

from .models import Chrono


@admin.register(Chrono)
class ChronoAdmin(admin.ModelAdmin):
    list_display = ("utilisateur", "content_type", "object_id", "demarre_le", "reprise_le", "cumul_s")
    list_filter = ("content_type",)
