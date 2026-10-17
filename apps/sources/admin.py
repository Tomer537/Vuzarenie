from django.contrib import admin

from .models import Feature, Partner, Partnership, ProgramFeature, UniversityFeature


@admin.register(Feature)
class FeatureAdmin(admin.ModelAdmin):
    list_display = ("name", "code")
    readonly_fields = ("code",)  # по коду команда find_features знает, как искать особенность


@admin.register(ProgramFeature)
class ProgramFeatureAdmin(admin.ModelAdmin):
    """Проверка находок find_features: прочитать цитату → «Подтверждено» или «Не подтвердилось»."""

    list_display = ("program", "feature", "status", "location", "checked_at")
    list_filter = ("status", "feature", "program__university")
    list_editable = ("status",)
    list_select_related = ("program__university", "program__direction", "feature")
    search_fields = ("program__name", "program__department", "program__direction__code", "quote")
    autocomplete_fields = ("program",)
    actions = ["confirm", "reject"]

    @admin.action(description="Подтвердить выбранные")
    def confirm(self, request, queryset):
        queryset.update(status=ProgramFeature.Status.CONFIRMED)

    @admin.action(description="Отклонить выбранные")
    def reject(self, request, queryset):
        queryset.update(status=ProgramFeature.Status.REJECTED)


class StatusActions:
    @admin.action(description="Подтвердить выбранные")
    def confirm(self, request, queryset):
        queryset.update(status=ProgramFeature.Status.CONFIRMED)

    @admin.action(description="Отклонить выбранные")
    def reject(self, request, queryset):
        queryset.update(status=ProgramFeature.Status.REJECTED)


@admin.register(UniversityFeature)
class UniversityFeatureAdmin(StatusActions, admin.ModelAdmin):
    """Особенности вуза целиком (найдены без кодов направлений): проверить по цитате."""

    list_display = ("university", "feature", "status", "location", "checked_at")
    list_filter = ("status", "feature", "university")
    list_editable = ("status",)
    search_fields = ("university__name", "university__short_name", "quote")
    autocomplete_fields = ("university",)
    actions = ["confirm", "reject"]


@admin.register(Partner)
class PartnerAdmin(admin.ModelAdmin):
    list_display = ("name", "website")
    search_fields = ("name",)


@admin.register(Partnership)
class PartnershipAdmin(StatusActions, admin.ModelAdmin):
    list_display = ("title", "university", "partner", "kind", "status", "checked_at")
    list_filter = ("status", "kind", "university", "partner")
    list_editable = ("status",)
    actions = ["confirm", "reject"]
    search_fields = ("title", "partner__name", "university__short_name")
    autocomplete_fields = ("university", "partner", "programs")
