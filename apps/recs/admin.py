from django.contrib import admin

from .models import UserInterest, UserPrefs


@admin.register(UserInterest)
class UserInterestAdmin(admin.ModelAdmin):
    list_display = ("user", "area", "state", "source", "updated_at")
    list_filter = ("state", "source", "area")
    search_fields = ("user__email",)
    autocomplete_fields = ("user",)


@admin.register(UserPrefs)
class UserPrefsAdmin(admin.ModelAdmin):
    list_display = ("user", "city", "place", "max_fee", "updated_at")
    list_filter = ("place",)
    search_fields = ("user__email", "city")
    autocomplete_fields = ("user",)
