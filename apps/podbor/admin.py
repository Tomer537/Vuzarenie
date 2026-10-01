from django.contrib import admin

from .models import ExamScore, SavedProgram


@admin.register(ExamScore)
class ExamScoreAdmin(admin.ModelAdmin):
    list_display = ("user", "subject", "score", "is_estimate", "updated_at")
    list_filter = ("subject", "is_estimate")
    search_fields = ("user__email",)
    autocomplete_fields = ("user",)


@admin.register(SavedProgram)
class SavedProgramAdmin(admin.ModelAdmin):
    list_display = ("user", "program", "created_at")
    search_fields = ("user__email", "program__name", "program__university__short_name")
    autocomplete_fields = ("user", "program")
