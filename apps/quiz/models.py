from django.conf import settings
from django.db import models
from django.db.models import Q


class InterestType(models.Model):
    """Один из 6 типов интересов по Холланду."""

    code = models.CharField("Код", max_length=1, unique=True)  # R, I, A, S, E, C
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
    interest_types = models.ManyToManyField(
        InterestType, related_name="areas", verbose_name="Типы интересов",
    )
    # Укрупнённые группы направлений: первые две цифры кода.
    # «09, 10» подходит к 09.03.01, 09.05.01, 10.03.01 и т. д.
    group_codes = models.CharField(
        "Группы направлений", max_length=100,
        help_text="Первые две цифры кодов через запятую, например: 09, 10",
    )

    class Meta:
        verbose_name = "область"
        verbose_name_plural = "области"
        ordering = ["name"]

    def __str__(self):
        return self.name

    def group_list(self):
        return [c.strip() for c in self.group_codes.split(",") if c.strip()]

    def direction_filter(self, prefix="code"):
        """Условие для отбора направлений этой области: code начинается с «09.» и т. п."""
        q = Q()
        for group in self.group_list():
            q |= Q(**{f"{prefix}__startswith": f"{group}."})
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


class QuizResult(models.Model):
    """Результат прохождения теста зарегистрированным пользователем."""

    user = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.CASCADE,
        related_name="quiz_results", verbose_name="Пользователь",
    )
    # Баллы по типам в процентах: {"I": 88, "R": 63, ...}
    scores = models.JSONField("Баллы по типам")
    created_at = models.DateTimeField("Дата", auto_now_add=True)

    class Meta:
        verbose_name = "результат теста"
        verbose_name_plural = "результаты теста"
        ordering = ["-created_at"]  # последний результат первым

    def __str__(self):
        return f"{self.user} · {self.created_at:%d.%m.%Y}"

    def top_codes(self, n=2):
        return [code for code, _ in sorted(self.scores.items(), key=lambda x: -x[1])[:n]]
