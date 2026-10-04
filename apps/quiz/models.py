from django.conf import settings
from django.db import models
from django.db.models import Q


class InterestType(models.Model):
    """Один из 6 типов интересов по Холланду."""

    # realistic, investigative, artistic, social, enterprising, conventional.
    # Код же используется в CSS (цвет типа) и как ключ в QuizResult.scores.
    code = models.CharField("Код", max_length=20, unique=True)
    name = models.CharField("Название", max_length=100)         # «Исследовательский»
    description = models.TextField("Описание", blank=True)      # показывается в результате
    order = models.PositiveSmallIntegerField("Порядок", default=0)

    class Meta:
        verbose_name = "тип интересов"
        verbose_name_plural = "типы интересов"
        ordering = ["order"]

    def __str__(self):
        return self.name


class InterestArea(models.Model):
    """Область (например, «IT»). Связывает типы интересов с направлениями."""

    name = models.CharField("Название", max_length=100)
    # Латиницей: it, math, physics… Совпадает с папкой фигур static/figures/<code>/
    code = models.SlugField("Код", max_length=20, unique=True)
    interest_types = models.ManyToManyField(
        InterestType, related_name="areas", verbose_name="Типы интересов",
    )
    # Тип, которому область «принадлежит»: по нему берётся цвет (визуальный план v3, 4.4).
    # interest_types — для подбора по тесту (их может быть несколько), main_type — один, для цвета.
    main_type = models.ForeignKey(
        InterestType, on_delete=models.PROTECT, null=True, blank=True,
        related_name="main_areas", verbose_name="Тип для цвета",
    )
    # Группы направлений (две цифры: «09» = все 09.xx.xx) или точные коды
    # направлений («38.03.01»), через запятую.
    group_codes = models.CharField(
        "Группы и направления", max_length=200,
        help_text="Через запятую: группы (09, 10) или точные коды (38.03.01)",
    )

    class Meta:
        verbose_name = "область"
        verbose_name_plural = "области"
        ordering = ["name"]

    def __str__(self):
        return self.name

    def group_list(self):
        return [c.strip() for c in self.group_codes.split(",") if c.strip()]

    @property
    def type_code(self):
        """Код типа для CSS-класса c--<код>, например 'investigative'."""
        return self.main_type.code if self.main_type_id else None

    def matches_code(self, direction_code):
        """Входит ли направление (например, '09.03.04') в эту область. Без запросов к базе."""
        for group in self.group_list():
            if len(group) == 2:
                if direction_code.startswith(f"{group}."):
                    return True
            elif direction_code == group:
                return True
        return False

    def direction_filter(self, prefix="code"):
        """Условие для отбора направлений этой области: code начинается с «09.» и т. п."""
        q = Q()
        for group in self.group_list():
            if len(group) == 2:  # группа: 09 → 09.03.01, 09.05.01…
                q |= Q(**{f"{prefix}__startswith": f"{group}."})
            else:                # точный код направления
                q |= Q(**{prefix: group})
        return q


class Question(models.Model):
    """Утверждение теста. Ответ по шкале: нравится / всё равно / не нравится."""

    text = models.CharField("Утверждение", max_length=255)
    interest_type = models.ForeignKey(
        InterestType, on_delete=models.PROTECT,
        related_name="questions", verbose_name="Тип интересов",
    )
    order = models.PositiveSmallIntegerField("Порядок", default=0)
    is_active = models.BooleanField("Показывать", default=True)

    class Meta:
        verbose_name = "вопрос"
        verbose_name_plural = "вопросы"
        ordering = ["order", "id"]

    def __str__(self):
        return self.text


class QuizItem(models.Model):
    """Занятие для адаптивного теста: «Спаять схему, которая включает свет по хлопку».

    Пары из двух занятий собираются на лету (план адаптивного теста, 4.1).
    Заполнено ровно одно поле: interest_type — общее занятие типа, area — занятие области.
    Тип занятия области берётся из area.main_type и отдельно не хранится.
    """

    text = models.CharField("Занятие", max_length=160)
    interest_type = models.ForeignKey(
        InterestType, on_delete=models.PROTECT, null=True, blank=True,
        related_name="quiz_items", verbose_name="Тип (общее занятие)",
    )
    area = models.ForeignKey(
        InterestArea, on_delete=models.PROTECT, null=True, blank=True,
        related_name="quiz_items", verbose_name="Область",
    )
    is_active = models.BooleanField("Активно", default=True)  # выключенное не попадает в новые пары
    created_at = models.DateTimeField("Создано", auto_now_add=True)

    class Meta:
        verbose_name = "занятие теста"
        verbose_name_plural = "занятия теста"
        ordering = ["id"]
        constraints = [
            models.CheckConstraint(
                condition=(
                    Q(interest_type__isnull=False, area__isnull=True)
                    | Q(interest_type__isnull=True, area__isnull=False)
                ),
                name="quiz_item_type_xor_area",
                violation_error_message="Укажите что-то одно: тип (общее занятие) или область.",
            ),
        ]

    def __str__(self):
        return self.text

    @property
    def type_code(self):
        """Код типа занятия: свой у общего, main_type области у занятия области."""
        if self.interest_type_id:
            return self.interest_type.code
        return self.area.type_code


class QuizResult(models.Model):
    """Результат прохождения теста зарегистрированным пользователем.

    version 1 — старый тест из 24 утверждений (есть только scores), такие результаты не читаются.
    version 2 — адаптивный тест (план адаптивного теста, 6.1).
    """

    class Confidence(models.TextChoices):
        CLEAR = "clear", "Ясный результат"
        MIXED = "mixed", "Широкие интересы"
        UNCLEAR = "unclear", "Явного типа нет"

    user = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.CASCADE,
        related_name="quiz_results", verbose_name="Пользователь",
    )
    version = models.PositiveSmallIntegerField("Версия теста", default=2)
    # Проценты по типам (type_scores): {"investigative": 71, "realistic": 58, ...}.
    # С version 2 — доля выборов, а не «насколько нравится»; 100% не бывает.
    scores = models.JSONField("Баллы по типам")
    area_scores = models.JSONField("Баллы по областям", default=dict, blank=True)  # только показанные области
    top_types = models.JSONField("Сильные типы", default=list, blank=True)  # коды, лучший первым, 0–3
    top_areas = models.JSONField("Подходящие области", default=list, blank=True)  # коды, лучшая первой, 0–4
    consistency = models.FloatField("Согласованность", null=True, blank=True)  # 0–1
    confidence = models.CharField("Уверенность", max_length=10, choices=Confidence.choices, blank=True)
    reason = models.CharField("Причина уверенности", max_length=20, blank=True)  # flat, inconsistent…
    questions_count = models.PositiveSmallIntegerField("Вопросов", null=True, blank=True)
    # Для отладки и quiz_explain: по seed и answers прохождение проигрывается заново
    seed = models.BigIntegerField("Seed", null=True, blank=True)
    answers = models.JSONField("Ответы", default=list, blank=True)
    created_at = models.DateTimeField("Дата", auto_now_add=True)

    class Meta:
        verbose_name = "результат теста"
        verbose_name_plural = "результаты теста"
        ordering = ["-created_at"]  # последний результат первым

    def __str__(self):
        return f"{self.user} · {self.created_at:%d.%m.%Y}"
