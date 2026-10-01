from django.contrib import admin
from .models import University, Direction, Program
from apps.scores.models import PassingScore, ProgramSubject


class ProgramInline(admin.TabularInline):
    model = Program
    extra = 0
    fields = ("direction", "name", "study_form", "duration_years", "tuition_fee", "url", "checked_at")
    autocomplete_fields = ("direction",)


class ProgramSubjectInline(admin.TabularInline):
    model = ProgramSubject
    extra = 0
    fields = ("subject", "min_score", "choice_group")


class PassingScoreInline(admin.TabularInline):
    model = PassingScore
    extra = 0


@admin.register(University)
class UniversityAdmin(admin.ModelAdmin):
    list_display = ("name", "short_name", "city")
    search_fields = ("name", "short_name", "city")
    prepopulated_fields = {"slug": ("name",)}
    inlines = [ProgramInline]


@admin.register(Direction)
class DirectionAdmin(admin.ModelAdmin):
    list_display = ("code", "name")
    search_fields = ("code", "name")


@admin.register(Program)
class ProgramAdmin(admin.ModelAdmin):
    list_display = ("name", "university", "direction", "study_form")
    list_filter = ("study_form", "university__city")
    search_fields = ("name", "university__name", "university__short_name", "direction__code")
    autocomplete_fields = ("university", "direction")
    inlines = [ProgramSubjectInline, PassingScoreInline]