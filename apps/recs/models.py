from django.conf import settings
from django.db import models


class UserInterest(models.Model):
    """«Мои интересы»: одна отмеченная (или снятая) область пользователя.

    Нет записи — область нейтральная. У гостя то же самое лежит в сессии (см. store.py).
    Правила, кто и когда меняет записи, — в interests.py (план, 3.3).
    """

    class State(models.TextChoices):
        ON = "on", "Интересно"
        OFF = "off", "Не моё"  # человек сам снял область, которую дал тест

    class Source(models.TextChoices):
        QUIZ = "quiz", "Тест"
        MANUAL = "manual", "Сам"  # ручное всегда важнее теста

    user = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.CASCADE,
        related_name="interests", verbose_name="Пользователь",
    )
    area = models.ForeignKey(
        "quiz.InterestArea", on_delete=models.CASCADE,
        related_name="user_interests", verbose_name="Область",
    )
    state = models.CharField("Состояние", max_length=3, choices=State.choices)
    source = models.CharField("Откуда", max_length=6, choices=Source.choices)
    created_at = models.DateTimeField("Добавлено", auto_now_add=True)
    updated_at = models.DateTimeField("Изменено", auto_now=True)

    class Meta:
        verbose_name = "интерес"
        verbose_name_plural = "мои интересы"
        ordering = ["user", "area__name"]
        constraints = [
            models.UniqueConstraint(fields=["user", "area"], name="unique_interest_per_user_area"),
        ]

    def __str__(self):
        return f"{self.user} · {self.area} · {self.get_state_display()} ({self.get_source_display()})"


class UserPrefs(models.Model):
    """Предпочтения из фильтров подбора: город, места, цена. Одна запись на пользователя.

    Поля only_areas нет: в подборе отмеченные чипы всегда сужают список (план, 3.6).
    """

    class Place(models.TextChoices):
        ANY = "any", "Бюджет и платное"
        BUDGET = "budget", "Только бюджет"
        PAID = "paid", "Только платное"

    user = models.OneToOneField(
        settings.AUTH_USER_MODEL, on_delete=models.CASCADE,
        related_name="recs_prefs", verbose_name="Пользователь",
    )
    # Как University.city; пусто — «Любой город» (готов переехать)
    city = models.CharField("Город", max_length=100, blank=True)
    place = models.CharField("Места", max_length=6, choices=Place.choices, default=Place.ANY)
    max_fee = models.PositiveIntegerField("Платное: не дороже, ₽ в год", null=True, blank=True)
    # Ни одного чипа не отмечено: «все области мне одинаково интересны» — интересы и тест
    # не поднимают области, пока человек не отметит чип, не пройдёт тест или не сбросит фильтры
    all_areas = models.BooleanField("Все области", default=False)
    updated_at = models.DateTimeField("Изменено", auto_now=True)

    class Meta:
        verbose_name = "предпочтения"
        verbose_name_plural = "предпочтения"

    def __str__(self):
        return f"{self.user} · {self.city or 'любой город'} · {self.get_place_display()}"
