"""Админка каталога: вузы, направления, программы.

Как удобнее заполнять:
1. Вуз → внизу его программы таблицей. Значок карандаша у программы
   открывает её страницу, где добавляются предметы ЕГЭ и проходные баллы.
2. Программы → фильтры справа «Предметы ЕГЭ: нет» и «Проходные баллы: нет»
   показывают, что ещё не заполнено. Это же — на главной админки.
3. На странице программы кнопка «Сохранить как новый объект» копирует программу:
   удобно, когда у вуза много похожих программ.
"""
import datetime

from django.contrib import admin, messages
from django.db.models import Count, Max
from django.urls import reverse
from django.utils.html import format_html

from apps.scores.models import PassingScore, ProgramSubject

from apps.sources.models import ProgramFeature

from .models import Direction, Faculty, Program, Track, University, UniversityPhoto


# ---------- фильтры «заполнено / не заполнено» ----------

class HasRelatedFilter(admin.SimpleListFilter):
    """Общий фильтр: есть ли у объекта связанные записи (related_name в relation)."""

    relation = ""

    def lookups(self, request, model_admin):
        return [("yes", "есть"), ("no", "нет")]

    def queryset(self, request, queryset):
        if self.value() == "yes":
            return queryset.filter(**{f"{self.relation}__isnull": False}).distinct()
        if self.value() == "no":
            return queryset.filter(**{f"{self.relation}__isnull": True})
        return queryset


class HasProgramsFilter(HasRelatedFilter):
    title = "программы"
    parameter_name = "has_programs"
    relation = "programs"


class HasSubjectsFilter(HasRelatedFilter):
    title = "предметы ЕГЭ"
    parameter_name = "has_subjects"
    relation = "subjects"


class HasScoresFilter(HasRelatedFilter):
    title = "проходные баллы"
    parameter_name = "has_scores"
    relation = "scores"


class HasFeeFilter(admin.SimpleListFilter):
    title = "стоимость"
    parameter_name = "has_fee"

    def lookups(self, request, model_admin):
        return [("yes", "указана"), ("no", "не указана")]

    def queryset(self, request, queryset):
        if self.value() == "yes":
            return queryset.filter(tuition_fee__isnull=False)
        if self.value() == "no":
            return queryset.filter(tuition_fee__isnull=True)
        return queryset


class LevelFilter(admin.SimpleListFilter):
    """Уровень по коду направления: 09.03.01 → «03» → бакалавриат."""

    title = "уровень"
    parameter_name = "level"

    def lookups(self, request, model_admin):
        return [("03", "Бакалавриат"), ("05", "Специалитет"), ("04", "Магистратура")]

    def queryset(self, request, queryset):
        if self.value():
            return queryset.filter(code__regex=rf"^\d\d\.{self.value()}\.")
        return queryset


class TodayCheckedMixin:
    """Поле «Дата проверки» сразу заполнено сегодняшним днём — не нужно жать «Сегодня»."""

    def formfield_for_dbfield(self, db_field, request, **kwargs):
        field = super().formfield_for_dbfield(db_field, request, **kwargs)
        if db_field.name == "checked_at" and field is not None:
            field.initial = datetime.date.today
        return field


# ---------- вставки (таблицы внутри страницы) ----------

class ProgramInline(TodayCheckedMixin, admin.TabularInline):
    model = Program
    extra = 0
    fields = (
        "direction", "name", "faculty", "department",
        "study_form", "duration_years", "tuition_fee", "url", "checked_at",
    )
    autocomplete_fields = ("direction",)

    def formfield_for_foreignkey(self, db_field, request, **kwargs):
        # В списке факультетов — только факультеты этого вуза
        if db_field.name == "faculty":
            university_id = request.resolver_match.kwargs.get("object_id")
            kwargs["queryset"] = Faculty.objects.filter(university_id=university_id)
        return super().formfield_for_foreignkey(db_field, request, **kwargs)
    show_change_link = True  # карандаш → страница программы с предметами и баллами


class FacultyInline(admin.TabularInline):
    model = Faculty
    extra = 0
    fields = ("short_name", "name", "position")


class TrackInline(admin.TabularInline):
    """Программы обучения внутри конкурса. Заполняет parse_bmstu с раздела вуза «Образование»."""
    model = Track
    extra = 0
    fields = ("code", "name", "department", "duration", "is_pilot", "is_industry", "is_adapted", "plan_url", "checked_at")
    verbose_name_plural = "Программы обучения внутри конкурса (профили)"


class ProgramFeatureInline(admin.TabularInline):
    model = ProgramFeature
    extra = 0
    fields = ("feature", "status", "quote", "location", "source_url", "checked_at")
    verbose_name_plural = "Особенности (гостайна, ВУЦ…) — находит find_features, подтверждает человек по цитате"


class ProgramSubjectInline(admin.TabularInline):
    model = ProgramSubject
    extra = 0
    fields = ("subject", "min_score", "choice_group")
    verbose_name_plural = "Предметы ЕГЭ (одинаковая «группа выбора» = один из них на выбор)"


class PassingScoreInline(TodayCheckedMixin, admin.TabularInline):
    model = PassingScore
    extra = 0
    fields = ("year", "place_type", "score", "mark", "avg_score", "places", "source_url", "checked_at")
    ordering = ("-year", "place_type")


class UniversityPhotoInline(admin.TabularInline):
    """Фото вуза (собирает fetch_photos). Неудачное — сними «Показывать», порядок — число в «Порядок».
    «Не загружается», размер и дату проверки ставят fetch_photos и check_photos — здесь только для чтения."""

    model = UniversityPhoto
    extra = 0
    fields = ("preview", "position", "is_visible", "is_broken", "size", "checked_at", "source_url")
    readonly_fields = ("preview", "is_broken", "size", "checked_at", "source_url")
    verbose_name_plural = ("Фото (python manage.py fetch_photos; неудачное — сними «Показывать»; "
                           "битые ищет check_photos)")

    @admin.display(description="Фото")
    def preview(self, obj):
        if not obj.src:
            return "—"
        return format_html('<a href="{0}" target="_blank"><img src="{0}" style="height:90px;border-radius:6px"></a>',
                           obj.src)

    @admin.display(description="Размер")
    def size(self, obj):
        return f"{obj.width}×{obj.height}" if obj.width and obj.height else "—"


# ---------- страницы ----------

@admin.register(University)
class UniversityAdmin(admin.ModelAdmin):
    list_display = ("name", "short_name", "city", "programs_count", "site_link")
    list_filter = (HasProgramsFilter, "city")
    search_fields = ("name", "short_name", "city")
    prepopulated_fields = {"slug": ("name",)}
    inlines = [FacultyInline, ProgramInline, UniversityPhotoInline]
    save_on_top = True
    actions = ["delete_photos"]
    fieldsets = (
        (None, {"fields": ("name", "short_name", "slug", "city")}),
        ("О вузе", {"fields": ("website", "description", "map_point", "yandex_maps_url")}),
    )

    def get_queryset(self, request):
        return super().get_queryset(request).annotate(programs_total=Count("programs"))

    @admin.display(description="Программ", ordering="programs_total")
    def programs_count(self, obj):
        return obj.programs_total

    @admin.action(description="Удалить фото у выбранных вузов")
    def delete_photos(self, request, queryset):
        # по одному, чтобы сработал post_delete и файлы убрались из media/
        photos = UniversityPhoto.objects.filter(university__in=queryset)
        count = photos.count()
        for photo in photos:
            photo.delete()
        self.message_user(request, f"Удалено фото: {count}.", messages.SUCCESS)

    @admin.display(description="На сайте")
    def site_link(self, obj):
        url = reverse("university_detail", args=[obj.slug])
        return format_html('<a href="{}" target="_blank" rel="noopener">открыть ↗</a>', url)


@admin.register(Direction)
class DirectionAdmin(admin.ModelAdmin):
    list_display = ("code", "name", "level", "programs_count")
    list_filter = (LevelFilter,)
    search_fields = ("code", "name")

    def get_queryset(self, request):
        return super().get_queryset(request).annotate(programs_total=Count("programs"))

    @admin.display(description="Программ", ordering="programs_total")
    def programs_count(self, obj):
        return obj.programs_total

    @admin.display(description="Уровень")
    def level(self, obj):
        return obj.level


@admin.register(Program)
class ProgramAdmin(TodayCheckedMixin, admin.ModelAdmin):
    list_display = (
        "name", "university_short", "direction_code", "study_form", "fee",
        "has_subjects", "last_score_year",
    )
    list_filter = (HasSubjectsFilter, HasScoresFilter, HasFeeFilter, "study_form", "university__city")
    list_select_related = ("university", "direction")
    search_fields = (
        "name", "department", "faculty__short_name", "faculty__name",
        "university__name", "university__short_name", "direction__code", "direction__name",
    )
    autocomplete_fields = ("university", "direction")
    inlines = [ProgramSubjectInline, PassingScoreInline, TrackInline, ProgramFeatureInline]
    save_as = True        # «Сохранить как новый объект» — копия программы
    save_on_top = True    # кнопки сохранения и сверху, не листать вниз
    list_per_page = 50
    fieldsets = (
        (None, {"fields": ("university", "direction", "name")}),
        ("Факультет и кафедра", {"fields": ("faculty", "department")}),
        ("Описание", {"fields": ("description",)}),
        ("Обучение", {"fields": (("study_form", "duration_years"), "tuition_fee")}),
        ("Источник", {"fields": ("url", "checked_at")}),
    )

    def formfield_for_foreignkey(self, db_field, request, **kwargs):
        if db_field.name == "faculty":
            object_id = request.resolver_match.kwargs.get("object_id")
            program = Program.objects.filter(pk=object_id).first() if object_id else None
            kwargs["queryset"] = (
                Faculty.objects.filter(university=program.university) if program
                else Faculty.objects.select_related("university")
            )
        return super().formfield_for_foreignkey(db_field, request, **kwargs)

    def get_queryset(self, request):
        return super().get_queryset(request).annotate(
            subjects_total=Count("subjects", distinct=True),
            last_year=Max("scores__year"),
        )

    @admin.display(description="Вуз", ordering="university__short_name")
    def university_short(self, obj):
        return obj.university.short_name or obj.university.name

    @admin.display(description="Код", ordering="direction__code")
    def direction_code(self, obj):
        return obj.direction.code

    @admin.display(description="₽ в год", ordering="tuition_fee")
    def fee(self, obj):
        # неразрывный пробел между тысячами: «250 000» не разъедется на две строки
        return f"{obj.tuition_fee:,}".replace(",", "\u00a0") if obj.tuition_fee else "—"

    @admin.display(description="ЕГЭ", boolean=True, ordering="subjects_total")
    def has_subjects(self, obj):
        return obj.subjects_total > 0

    @admin.display(description="Баллы за", ordering="last_year")
    def last_score_year(self, obj):
        return obj.last_year or "—"
