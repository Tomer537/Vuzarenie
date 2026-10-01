from django.contrib import admin

from .models import InterestArea, InterestType, Question, QuizResult


class QuestionInline(admin.TabularInline):
    model = Question
    extra = 0
    fields = ("order", "text", "is_active")


@admin.register(InterestType)
class InterestTypeAdmin(admin.ModelAdmin):
    list_display = ("order", "code", "name")
    list_display_links = ("code", "name")
    inlines = [QuestionInline]  # вопросы типа правятся прямо на его странице


@admin.register(InterestArea)
class InterestAreaAdmin(admin.ModelAdmin):
    list_display = ("name", "code", "main_type", "group_codes")
    list_editable = ("main_type",)  # цвет области меняется прямо в списке
    filter_horizontal = ("interest_types",)


@admin.register(Question)
class QuestionAdmin(admin.ModelAdmin):
    list_display = ("order", "text", "interest_type", "is_active")
    list_display_links = ("text",)
    list_filter = ("interest_type", "is_active")
    list_editable = ("order", "is_active")
    search_fields = ("text",)


@admin.register(QuizResult)
class QuizResultAdmin(admin.ModelAdmin):
    list_display = ("user", "created_at", "scores")
    search_fields = ("user__email",)
    readonly_fields = ("user", "scores", "created_at")
