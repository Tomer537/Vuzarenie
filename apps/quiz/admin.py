from django.contrib import admin
from django.db.models import Q

from .models import InterestArea, InterestType, Question, QuizItem, QuizResult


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


class ItemTypeFilter(admin.SimpleListFilter):
    """Фильтр «Тип»: и общие занятия типа, и занятия его областей (тип области — main_type)."""

    title = "тип"
    parameter_name = "type"

    def lookups(self, request, model_admin):
        return InterestType.objects.values_list("code", "name")

    def queryset(self, request, queryset):
        if self.value():
            return queryset.filter(
                Q(interest_type__code=self.value()) | Q(area__main_type__code=self.value())
            )
        return queryset


@admin.register(QuizItem)
class QuizItemAdmin(admin.ModelAdmin):
    list_display = ("text", "item_type", "area", "is_active")
    list_filter = (ItemTypeFilter, "area", "is_active")
    list_editable = ("is_active",)
    list_select_related = ("interest_type", "area__main_type")
    search_fields = ("text",)
    fields = ("text", "interest_type", "area", "is_active")

    @admin.display(description="Тип")
    def item_type(self, item):
        return item.interest_type or (item.area.main_type if item.area_id else None)


@admin.register(QuizResult)
class QuizResultAdmin(admin.ModelAdmin):
    list_display = ("user", "created_at", "version", "confidence", "top_types", "top_areas")
    list_filter = ("version", "confidence")
    search_fields = ("user__email",)
    readonly_fields = (
        "user", "created_at", "version", "confidence", "reason", "consistency",
        "top_types", "top_areas", "scores", "area_scores", "questions_count", "seed", "answers",
    )
