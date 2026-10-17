from django.contrib import admin
from .models import AdmissionResult, PassingScore, ProgramSubject, Subject


@admin.register(PassingScore)
class PassingScoreAdmin(admin.ModelAdmin):
    list_display = ("program", "year", "place_type", "score", "places", "checked_at")
    list_filter = ("year", "place_type", "program__university")
    list_select_related = ("program__university",)
    search_fields = ("program__name", "program__university__name", "program__university__short_name")
    autocomplete_fields = ("program",)
    list_per_page = 50


@admin.register(Subject)
class SubjectAdmin(admin.ModelAdmin):
    list_display = ("order", "name", "code", "is_ege")
    list_display_links = ("name",)
    list_editable = ("order",)


@admin.register(ProgramSubject)
class ProgramSubjectAdmin(admin.ModelAdmin):
    list_display = ("program", "subject", "min_score", "choice_group")
    list_filter = ("subject",)
    list_select_related = ("program__university", "subject")
    search_fields = ("program__name", "program__university__short_name")
    autocomplete_fields = ("program",)


@admin.register(AdmissionResult)
class AdmissionResultAdmin(admin.ModelAdmin):
    list_display = ("university", "direction", "year", "form", "federal", "paid", "avg_raw", "year_note")
    list_filter = ("year", "university")
    list_select_related = ("university", "direction")
    search_fields = ("direction__code", "direction__name", "university__short_name")
