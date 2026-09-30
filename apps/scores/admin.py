from django.contrib import admin
from .models import PassingScore


@admin.register(PassingScore)
class PassingScoreAdmin(admin.ModelAdmin):
    list_display = ("program", "year", "place_type", "score", "places", "checked_at")
    list_filter = ("year", "place_type")
    search_fields = ("program__name", "program__university__name", "program__university__short_name")
    autocomplete_fields = ("program",)