from django.contrib import admin

from .models import Synchronisation


@admin.register(Synchronisation)
class SynchronisationAdmin(admin.ModelAdmin):
    list_display = ("le", "par", "reussie", "resume")
    list_filter = ("reussie",)
