from django.core.exceptions import ValidationError
from django.db import models

# Естественные ключи: в фикстурах записи ссылаются друг на друга не по id
# (у каждого в базе id свои), а по slug, коду направления и т. п.
# Выгрузка: dumpdata … --natural-foreign --natural-primary


class UniversityManager(models.Manager):
    def get_by_natural_key(self, slug):
        return self.get(slug=slug)


class DirectionManager(models.Manager):
    def get_by_natural_key(self, code):
        return self.get(code=code)


class ProgramManager(models.Manager):
    def get_by_natural_key(self, university_slug, direction_code, name):
        # Та же тройка, по которой программу ищет import_csv
        return self.get(university__slug=university_slug, direction__code=direction_code, name=name)


def parse_map_point(value):
    """«55.702868, 37.530865» (широта, долгота) → (55.702868, 37.530865) или None."""
    parts = (value or "").replace(";", ",").split(",")
    if len(parts) != 2:
        return None
    try:
        lat, lon = (float(p.strip()) for p in parts)
    except ValueError:
        return None
    if not (-90 <= lat <= 90 and -180 <= lon <= 180):
        return None
    return lat, lon


def validate_map_point(value):
    if parse_map_point(value) is None:
        raise ValidationError("Нужны координаты через запятую: широта, долгота — например 55.702868, 37.530865")


class University(models.Model):
    name = models.CharField("Название", max_length=255)
    short_name = models.CharField("Сокращение", max_length=50, blank=True)
    slug = models.SlugField("Адрес", unique=True)
    city = models.CharField("Город", max_length=100)
    website = models.URLField("Сайт", blank=True)
    description = models.TextField("Описание", blank=True)
    map_point = models.CharField(
        "Точка на карте", max_length=50, blank=True, validators=[validate_map_point],
        help_text="Широта, долгота — например 55.702868, 37.530865. На openstreetmap.org: правый клик по зданию "
                  "вуза → «Показать адрес», координаты будут слева. Пусто — карты на странице вуза нет.",
    )

    objects = UniversityManager()

    class Meta:
        verbose_name = "вуз"
        verbose_name_plural = "вузы"
        ordering = ["name"]

    def __str__(self):
        return self.name

    def natural_key(self):
        return (self.slug,)

    @property
    def map_lat(self):
        """Широта для карты на странице вуза («55.702868») или None — карты нет."""
        point = parse_map_point(self.map_point)
        return f"{point[0]:.6f}" if point else None

    @property
    def map_lon(self):
        """Долгота («37.530865») или None."""
        point = parse_map_point(self.map_point)
        return f"{point[1]:.6f}" if point else None



class Direction(models.Model):
    code = models.CharField("Код", max_length=8, unique=True)
    name = models.CharField("Название", max_length=255)

    objects = DirectionManager()

    @property
    def level(self):
        levels = {"03": "Бакалавриат", "05": "Специалитет", "04": "Магистратура"}
        return levels.get(self.code[3:5], "")

    class Meta:
        verbose_name = "направление"
        verbose_name_plural = "направления"
        ordering = ["code"]

    def __str__(self):
        return f"{self.code} {self.name}"

    def natural_key(self):
        return (self.code,)


class Program(models.Model):
    class StudyForm(models.TextChoices):
        FULL_TIME = "full", "Очная"
        MIXED = "mixed", "Очно-заочная"
        PART_TIME = "part", "Заочная"

    university = models.ForeignKey(
        University,
        on_delete=models.CASCADE,
        related_name="programs",
        verbose_name="Вуз",
    )
    direction = models.ForeignKey(
        Direction,
        on_delete=models.PROTECT,
        related_name="programs",
        verbose_name="Направление",
    )
    name = models.CharField("Название программы", max_length=255)
    study_form = models.CharField(
        "Форма обучения", max_length=10,
        choices=StudyForm.choices, default=StudyForm.FULL_TIME,
    )
    duration_years = models.PositiveSmallIntegerField("Срок, лет", null=True, blank=True)
    tuition_fee = models.PositiveIntegerField("Стоимость в год, ₽", null=True, blank=True)
    url = models.URLField("Страница программы (источник)", blank=True)
    checked_at = models.DateField("Дата проверки", null=True, blank=True)

    objects = ProgramManager()

    class Meta:
        verbose_name = "программа"
        verbose_name_plural = "программы"
        ordering = ["university", "direction__code", "name"]

    def __str__(self):
        return f"{self.name} ({self.university.short_name or self.university.name})"

    def natural_key(self):
        return (self.university.slug, self.direction.code, self.name)

    natural_key.dependencies = ["catalog.university", "catalog.direction"]
