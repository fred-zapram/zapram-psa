from django.contrib import admin

from .models import PreferenceLangue


@admin.register(PreferenceLangue)
class PreferenceLangueAdmin(admin.ModelAdmin):
    list_display = ("user", "langue")
    list_filter = ("langue",)
