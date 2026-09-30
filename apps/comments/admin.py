from django.contrib import admin

from .models import Comment


@admin.register(Comment)
class CommentAdmin(admin.ModelAdmin):
    list_display = ("created_at", "university", "user", "short_text", "parent", "status", "edited_at")
    list_filter = ("status", "created_at")
    search_fields = ("text", "user__email", "university__name", "university__short_name")
    list_editable = ("status",)
    autocomplete_fields = ("user", "university")
    raw_id_fields = ("parent",)
    actions = ["hide", "publish"]

    @admin.display(description="Текст")
    def short_text(self, obj):
        return obj.text[:80]

    @admin.action(description="Скрыть выбранные")
    def hide(self, request, queryset):
        queryset.update(status="hidden")

    @admin.action(description="Опубликовать выбранные")
    def publish(self, request, queryset):
        queryset.update(status="published")
