import re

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


class FacultyManager(models.Manager):
    def get_by_natural_key(self, university_slug, name):
        return self.get(university__slug=university_slug, name=name)


class ProgramManager(models.Manager):
    def get_by_natural_key(self, university_slug, direction_code, name, department=""):
        # Вуз + направление + название (+ кафедра: у ИУ6 и ИУ5 направление и название могут совпасть).
        # Старые фикстуры с ключом из трёх частей тоже грузятся — кафедра в них пустая
        return self.get(
            university__slug=university_slug, direction__code=direction_code, name=name, department=department,
        )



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


class Faculty(models.Model):
    """Факультет (или институт) вуза. Нужен, только если программы вуза делятся по факультетам
    (Бауманка: ИУ, МТ…). У вуза без факультетов (ЦУ) их просто нет — вкладка «Программы» плоская."""
    university = models.ForeignKey(
        University, on_delete=models.CASCADE, related_name="faculties", verbose_name="Вуз",
    )
    short_name = models.CharField("Сокращение", max_length=30, blank=True, help_text="Например, ИУ")
    name = models.CharField("Название", max_length=255, help_text="Например, Информатика и системы управления")
    position = models.PositiveSmallIntegerField("Порядок", default=0, help_text="Меньше — выше в списке")

    objects = FacultyManager()

    class Meta:
        verbose_name = "факультет"
        verbose_name_plural = "факультеты"
        ordering = ["university", "position", "short_name", "name"]
        constraints = [
            models.UniqueConstraint(fields=["university", "name"], name="faculty_unique_name"),
        ]

    def __str__(self):
        return f"{self.short_name} — {self.name}" if self.short_name else self.name

    def natural_key(self):
        return (self.university.slug, self.name)

    natural_key.dependencies = ["catalog.university"]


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
    name = models.CharField(
        "Название программы", max_length=255, blank=True,
        help_text="Только если у вуза своё название профиля, например «Наноинженерия в машиностроении». "
                  "Пусто — подставится название направления",
    )
    faculty = models.ForeignKey(
        Faculty, on_delete=models.SET_NULL, null=True, blank=True,
        related_name="programs", verbose_name="Факультет",
        help_text="Пусто — программа без факультета (или у вуза их нет)",
    )
    department = models.CharField(
        "Кафедра", max_length=255, blank=True,
        help_text="Код и название через дефис с пробелами: «ИУ7 - Программное обеспечение ЭВМ и ИТ». На сайте дефис станет длинным тире. Пусто — не показываем",
    )
    description = models.TextField(
        "Описание", blank=True,
        help_text="1–3 предложения своими словами: чему учат, кем работают. Не копировать с сайта вуза",
    )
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

    @property
    def department_parts(self):
        """«ИУ7 - Программное обеспечение ЭВМ и ИТ» → ("ИУ7", "Программное обеспечение ЭВМ и ИТ").
        Разделитель — первый « - » (в админке пишем дефис; длинное и среднее тире тоже понимаем).
        Без разделителя — ("", весь текст); пусто — ("", "")."""
        parts = re.split(r"\s+[-–—]\s+", self.department.strip(), maxsplit=1)
        return (parts[0], parts[1]) if len(parts) == 2 else ("", parts[0])

    @property
    def department_code(self):
        """«ИУ7» для подписей карточек; кода нет — название кафедры целиком; пусто — ""."""
        code, title = self.department_parts
        return code or title

    @property
    def department_display(self):
        """Для вкладки «Программы»: «ИУ7 — Программное обеспечение ЭВМ и ИТ» (с длинным тире)."""
        code, title = self.department_parts
        return f"{code} — {title}" if code else title

    @property
    def title(self):
        """Заголовок программы везде на сайте: «ИУ6 — Компьютерные системы и сети».
        Кафедры нет — название программы. В базе только код кафедры («ПС4») — «ПС4 — название программы»,
        чтобы не остаться с одним кодом."""
        if not self.department.strip():
            return self.name
        code, name = self.department_parts
        if not code and re.fullmatch(r"[A-Za-zА-Яа-я]{1,5}[\d,.]*", name):
            return f"{name} — {self.name}"
        return self.department_display

    @property
    def subtitle(self):
        """Название программы под заголовком — только если оно своё (не совпадает с направлением) и ещё не в заголовке."""
        if not self.department.strip() or not self.name_differs:
            return ""
        return "" if self.name in self.title else self.name

    @property
    def name_differs(self):
        """Название программы не повторяет название направления — его стоит показать отдельно."""
        return self.name.strip().lower() != self.direction.name.strip().lower()

    def save(self, *args, **kwargs):
        # Пустое название = название направления (у Бауманки профиль часто так и называется)
        if not self.name.strip() and self.direction_id:
            self.name = self.direction.name
        super().save(*args, **kwargs)

    def clean(self):
        # Факультет чужого вуза — опечатка в админке, не сохраняем
        if self.faculty_id and self.university_id and self.faculty.university_id != self.university_id:
            raise ValidationError({"faculty": "Этот факультет относится к другому вузу"})

    def natural_key(self):
        key = (self.university.slug, self.direction.code, self.name)
        # Кафедра в ключе только если есть: старые ключи из трёх частей остаются прежними
        return key + (self.department,) if self.department else key

    natural_key.dependencies = ["catalog.university", "catalog.direction", "catalog.faculty"]


class Track(models.Model):
    """Программа обучения (профиль, «направленность») внутри конкурса.

    Program — это конкурс: то, куда подают документы и у чего проходной балл.
    У Бауманки конкурс — направление + кафедра, а внутри может быть несколько профилей:
    у ФН11 на 02.03.01 их три, и проходной у них общий. Профили берутся
    из раздела вуза «Сведения об образовательной организации» → «Образование».
    """

    program = models.ForeignKey(Program, on_delete=models.CASCADE, related_name="tracks", verbose_name="Конкурс")
    code = models.CharField("Код у вуза", max_length=40, help_text="Например, 09.03.04-01 у Бауманки")
    name = models.CharField("Название", max_length=500)
    department = models.CharField("Кафедра", max_length=50, blank=True, help_text="Код кафедры, например ИУ7")
    duration = models.CharField("Срок обучения", max_length=50, blank=True, help_text="Как у вуза: «5 лет 10 месяцев»")
    is_pilot = models.BooleanField(
        "Пилотный проект", default=False,
        help_text="Новая система высшего образования (базовое высшее), в которой участвует вуз",
    )
    is_industry = models.BooleanField("Отраслевая", default=False, help_text="Вуз пометил программу «(отраслевая)»")
    is_adapted = models.BooleanField(
        "Адаптационный план", default=False, help_text="Вуз пометил программу «(адаптационный план)»",
    )
    plan_url = models.URLField("Учебный план", max_length=500, blank=True)
    source_url = models.URLField("Источник", max_length=500)
    checked_at = models.DateField("Дата проверки")

    class Meta:
        verbose_name = "программа обучения (профиль)"
        verbose_name_plural = "программы обучения (профили)"
        ordering = ["program", "is_adapted", "code"]
        constraints = [models.UniqueConstraint(fields=["program", "code"], name="track_unique_code")]

    def __str__(self):
        return f"{self.code} {self.name}"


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
