from django.contrib import admin, messages

from . import services
from .models import NewsItem, NewsSource


class HasErrorFilter(admin.SimpleListFilter):
    title = "последняя проверка"
    parameter_name = "has_error"

    def lookups(self, request, model_admin):
        return [("no", "без ошибок"), ("yes", "с ошибкой")]

    def queryset(self, request, queryset):
        if self.value() == "yes":
            return queryset.exclude(last_error="")
        if self.value() == "no":
            return queryset.filter(last_error="")
        return queryset


@admin.register(NewsSource)
class NewsSourceAdmin(admin.ModelAdmin):
    list_display = ("university", "kind", "url", "is_active", "auto_publish", "last_checked_at", "is_ok")
    list_filter = (HasErrorFilter, "kind", "is_active", "auto_publish")
    list_editable = ("is_active", "auto_publish")
    search_fields = ("university__name", "university__short_name", "url")
    autocomplete_fields = ("university",)
    readonly_fields = ("last_checked_at", "last_error", "created_at")
    actions = ["try_parse", "collect_now"]
    fieldsets = (
        (None, {"fields": ("university", "kind", "url", "is_active", "auto_publish", "as_browser")}),
        ("Где что лежит (для HTML и JSON)", {"fields": (
            "item_selector", "title_selector", "link_selector", "date_selector", "summary_selector", "link_base",
        )}),
        ("Состояние", {"fields": ("last_checked_at", "last_error", "created_at")}),
    )

    @admin.display(description="Без ошибок", boolean=True)
    def is_ok(self, obj):
        return not obj.last_error  # зелёная галочка — последняя проверка прошла

    @admin.action(description="Пробный разбор (без сохранения)")
    def try_parse(self, request, queryset):
        """Показывает первые найденные заголовки — так удобно подбирать селекторы."""
        for source in queryset[:5]:
            try:
                items = services.parse_source(source, services.fetch(source.url, source.as_browser))
            except Exception as e:
                self.message_user(request, f"{source}: ошибка — {e}", messages.ERROR)
                continue
            if not items:
                self.message_user(request, f"{source}: ничего не нашлось, проверь селекторы", messages.WARNING)
                continue
            sample = "; ".join(
                f"{i['title'][:60]} ({i['published_at']:%d.%m.%Y})" if i["published_at"] else i["title"][:60]
                for i in items[:3]
            )
            self.message_user(request, f"{source}: найдено {len(items)}. Например: {sample}")

    @admin.action(description="Собрать новости сейчас")
    def collect_now(self, request, queryset):
        found, new, errors = services.collect_all(queryset, log=lambda *_: None)
        level = messages.WARNING if errors else messages.SUCCESS
        self.message_user(request, f"Найдено {found}, новых {new}, ошибок {errors}", level)


@admin.register(NewsItem)
class NewsItemAdmin(admin.ModelAdmin):
    list_display = ("title", "university", "published_at", "status", "created_at")
    list_filter = ("status", "university", "source__kind")
    list_editable = ("status",)
    search_fields = ("title", "summary", "university__name", "university__short_name")
    readonly_fields = ("source", "university", "url", "url_hash", "created_at")
    date_hierarchy = "published_at"
    actions = ["publish", "hide"]

    @admin.action(description="Опубликовать выбранные")
    def publish(self, request, queryset):
        queryset.update(status=NewsItem.Status.PUBLISHED)

    @admin.action(description="Скрыть выбранные")
    def hide(self, request, queryset):
        queryset.update(status=NewsItem.Status.HIDDEN)
