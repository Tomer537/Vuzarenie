from django.core.exceptions import ValidationError
from django.db import models
from django.db.models.signals import post_delete
from django.dispatch import receiver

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
    yandex_maps_url = models.URLField(
        "Организация на Яндекс Картах", max_length=500, blank=True,
        help_text="Только для сбора фото (python manage.py fetch_photos). Найди вуз на yandex.ru/maps, "
                  "открой карточку и скопируй ссылку из адресной строки — вида "
                  "https://yandex.ru/maps/org/<имя>/<цифры>/. Пусто — фото не собираются.",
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


def photo_upload_to(photo, filename):
    """media/universities/<slug вуза>/<имя файла>"""
    return f"universities/{photo.university.slug}/{filename}"


class UniversityPhoto(models.Model):
    """Фото вуза для плитки-галереи на странице вуза. Собирает команда fetch_photos.

    По умолчанию храним только ссылку на фото у Яндекса (source_url), картинку браузер
    берёт прямо оттуда. С флагом --download команда скачивает файл к нам в media/.
    """

    university = models.ForeignKey(
        University, on_delete=models.CASCADE, related_name="photos", verbose_name="Вуз",
    )
    # Пусто — фото не скачано, картинка грузится прямо с Яндекса по source_url (см. src)
    image = models.ImageField("Файл фото", upload_to=photo_upload_to, blank=True)
    # Ключ фото у источника (у Яндекса «1234567/2a00…»): по нему не скачиваем одно фото дважды
    source_key = models.CharField("Ключ у источника", max_length=200, blank=True)
    source_url = models.URLField("Откуда взято", max_length=500, blank=True)
    position = models.PositiveSmallIntegerField("Порядок", default=0)
    is_visible = models.BooleanField(
        "Показывать", default=True,
        help_text="Сними галочку, если фото неудачное: команда не скачает его снова.",
    )
    # Результат проверки, а не ручное решение (это is_visible). Битые не удаляем:
    # по source_key они остаются «известными», и fetch_photos не добавит их снова
    is_broken = models.BooleanField(
        "Не загружается", default=False,
        help_text="Битая ссылка, не картинка или меньше 400 px — ставят fetch_photos и check_photos.",
    )
    # Размеры той картинки, что видит браузер (свой файл или source_url): <img width height> против прыжков сетки.
    # Заполняет photos.py явно, без width_field у ImageField: тот обнуляет их, когда файла нет (режим links)
    width = models.PositiveIntegerField("Ширина", null=True, blank=True)
    height = models.PositiveIntegerField("Высота", null=True, blank=True)
    fetched_at = models.DateTimeField("Скачано", auto_now_add=True)
    checked_at = models.DateTimeField("Проверено", null=True, blank=True)

    class Meta:
        verbose_name = "фото вуза"
        verbose_name_plural = "фото вузов"
        ordering = ["university", "position", "id"]
        constraints = [
            models.UniqueConstraint(
                fields=["university", "source_key"],
                condition=~models.Q(source_key=""),
                name="unique_university_photo_source",
            ),
        ]

    def __str__(self):
        return f"Фото {self.position} — {self.university}"

    @property
    def src(self):
        """Адрес картинки для <img src>: свой файл, если скачан, иначе ссылка на Яндекс."""
        return self.image.url if self.image else self.source_url


@receiver(post_delete, sender=UniversityPhoto)
def delete_photo_file(sender, instance, **kwargs):
    """Удалили фото в админке (или вместе с вузом) — убираем и файл из media/."""
    if instance.image:
        instance.image.delete(save=False)
