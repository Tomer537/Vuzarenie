from django.db import models

from apps.catalog.models import Program


class PassingScoreManager(models.Manager):
    def get_by_natural_key(self, *key):
        # Ключ = ключ программы (3 или 4 части, см. Program.natural_key) + год + тип места
        *program_key, year, place_type = key
        program = Program.objects.get_by_natural_key(*program_key)
        return self.get(program=program, year=year, place_type=place_type)


class SubjectManager(models.Manager):
    def get_by_natural_key(self, code):
        return self.get(code=code)


class ProgramSubjectManager(models.Manager):
    def get_by_natural_key(self, *key):
        # Ключ = ключ программы (3 или 4 части) + код предмета
        *program_key, subject_code = key
        program = Program.objects.get_by_natural_key(*program_key)
        return self.get(program=program, subject__code=subject_code)


class PassingScore(models.Model):
    class PlaceType(models.TextChoices):
        BUDGET = "budget", "Бюджет"
        PAID = "paid", "Платное"

    class Mark(models.TextChoices):
        """Почему вместо проходного балла пусто — со слов самого вуза."""
        BENEFIT = "benefit", "Все места заняли льготники (БВИ, квоты)"
        NOT_FILLED = "not_filled", "Заняты не все места"
        NO_PLACES = "no_places", "Мест не было"

    program = models.ForeignKey(
        "catalog.Program",
        on_delete=models.CASCADE,
        related_name="scores",
        verbose_name="Программа",
    )
    year = models.PositiveSmallIntegerField("Год")
    place_type = models.CharField("Тип места", max_length=10, choices=PlaceType.choices)
    score = models.PositiveSmallIntegerField("Проходная сумма баллов", null=True, blank=True)
    places = models.PositiveSmallIntegerField("Число мест", null=True, blank=True)
    mark = models.CharField(
        "Вместо балла", max_length=12, choices=Mark.choices, blank=True,
        help_text="Если проходного балла нет — почему, со слов вуза",
    )
    avg_score = models.DecimalField(
        "Средний балл зачисленных", max_digits=5, decimal_places=2, null=True, blank=True,
        help_text="Не путать с проходным (минимальным): средний всегда выше",
    )
    source_url = models.URLField("Источник")
    checked_at = models.DateField("Дата проверки")

    objects = PassingScoreManager()

    class Meta:
        verbose_name = "проходной балл"
        verbose_name_plural = "проходные баллы"
        ordering = ["program", "-year", "place_type"]
        constraints = [
            models.UniqueConstraint(
                fields=["program", "year", "place_type"],
                name="unique_score_per_program_year_type",
            )
        ]

    def __str__(self):
        return f"{self.program} · {self.year} · {self.get_place_type_display()}"

    def natural_key(self):
        return self.program.natural_key() + (self.year, self.place_type)

    natural_key.dependencies = ["catalog.program"]

class Subject(models.Model):
    """Вступительное испытание: предмет ЕГЭ или испытание вуза (творческое, профессиональное)."""

    code = models.SlugField("Код", max_length=20, unique=True)  # math, russian, physics…
    name = models.CharField("Название", max_length=100)
    is_ege = models.BooleanField("Это ЕГЭ", default=True)  # False — испытание проводит сам вуз
    order = models.PositiveSmallIntegerField("Порядок", default=0)

    objects = SubjectManager()

    class Meta:
        verbose_name = "предмет"
        verbose_name_plural = "предметы"
        ordering = ["order", "name"]

    def __str__(self):
        return self.name

    def natural_key(self):
        return (self.code,)


class ProgramSubject(models.Model):
    """Какой предмет нужен для поступления на программу.

    Предметы с одинаковым choice_group — «один на выбор» (например, физика или
    информатика). Пустой choice_group — предмет обязателен.
    """

    program = models.ForeignKey(
        "catalog.Program", on_delete=models.CASCADE,
        related_name="subjects", verbose_name="Программа",
    )
    subject = models.ForeignKey(
        Subject, on_delete=models.PROTECT,
        related_name="programs", verbose_name="Предмет",
    )
    min_score = models.PositiveSmallIntegerField("Минимальный балл", null=True, blank=True)
    choice_group = models.PositiveSmallIntegerField(
        "Группа выбора", null=True, blank=True,
        help_text="Одинаковый номер у предметов «на выбор». Пусто — обязательный предмет.",
    )

    objects = ProgramSubjectManager()

    class Meta:
        verbose_name = "предмет программы"
        verbose_name_plural = "предметы программы"
        ordering = ["program", "choice_group", "subject__order"]
        constraints = [
            models.UniqueConstraint(fields=["program", "subject"], name="unique_subject_per_program"),
        ]

    def __str__(self):
        return f"{self.program} · {self.subject}"

    def natural_key(self):
        return self.program.natural_key() + (self.subject.code,)

    natural_key.dependencies = ["catalog.program", "scores.subject"]


class AdmissionResult(models.Model):
    """«Информация о результатах приёма» из раздела вуза /sveden/education/: по направлению, не по конкурсу.
    Сколько зачислили на бюджет и платное и средний балл. Средний вузы пишут по-разному
    (сумма за все экзамены или за один) — поэтому хранится и как написано (avg_raw)."""

    university = models.ForeignKey(
        "catalog.University", on_delete=models.CASCADE, related_name="admission_results", verbose_name="Вуз",
    )
    direction = models.ForeignKey(
        "catalog.Direction", on_delete=models.PROTECT, related_name="admission_results", verbose_name="Направление",
    )
    year = models.PositiveSmallIntegerField("Год приёма")
    year_note = models.CharField(
        "Откуда год", max_length=200, blank=True,
        help_text="В таблице вуза года нет — пусто, если год указан на странице",
    )
    form = models.CharField("Форма обучения", max_length=50, blank=True)
    federal = models.PositiveIntegerField("Зачислено: федеральный бюджет", null=True, blank=True)
    regional = models.PositiveIntegerField("Зачислено: бюджет региона", null=True, blank=True)
    local = models.PositiveIntegerField("Зачислено: местный бюджет", null=True, blank=True)
    paid = models.PositiveIntegerField("Зачислено: платное", null=True, blank=True)
    avg_budget = models.DecimalField("Средний балл: бюджет", max_digits=6, decimal_places=2, null=True, blank=True)
    avg_paid = models.DecimalField("Средний балл: платное", max_digits=6, decimal_places=2, null=True, blank=True)
    avg_raw = models.CharField("Средний балл, как у вуза", max_length=100, blank=True)
    source_url = models.URLField("Источник", max_length=500)
    checked_at = models.DateField("Дата проверки")

    class Meta:
        verbose_name = "результат приёма по направлению"
        verbose_name_plural = "результаты приёма по направлениям"
        ordering = ["university", "-year", "direction"]
        constraints = [
            models.UniqueConstraint(fields=["university", "direction", "year", "form"], name="admission_result_unique"),
        ]

    def __str__(self):
        return f"{self.university} · {self.direction.code} · {self.year}"
