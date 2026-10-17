"""Что собираем с сайтов и из документов вузов, кроме баллов и программ.

Главное правило: у каждого факта есть источник (ссылка) и дата проверки,
а у найденного в документе — дословная цитата. Нет цитаты — нет факта.
"""
from django.db import models


class Feature(models.Model):
    """Особенность конкурса, важная абитуриенту: допуск к гостайне, военный учебный центр…
    Справочник заполняет миграция; как искать каждую особенность в документах — apps/sources/features.py."""

    code = models.SlugField("Код", max_length=30, unique=True)
    name = models.CharField("Название", max_length=200)
    description = models.TextField("Что это значит для абитуриента", blank=True)

    class Meta:
        verbose_name = "особенность"
        verbose_name_plural = "особенности (справочник)"
        ordering = ["name"]

    def __str__(self):
        return self.name


class ProgramFeature(models.Model):
    """Особенность у конкурса. Поиск по документам создаёт «на проверке», человек подтверждает по цитате."""

    class Status(models.TextChoices):
        PENDING = "pending", "На проверке"
        CONFIRMED = "confirmed", "Подтверждено"
        REJECTED = "rejected", "Не подтвердилось"

    program = models.ForeignKey(
        "catalog.Program", on_delete=models.CASCADE, related_name="features", verbose_name="Конкурс",
    )
    feature = models.ForeignKey(Feature, on_delete=models.PROTECT, related_name="programs", verbose_name="Особенность")
    quote = models.TextField("Цитата из документа", help_text="Дословно: по ней проверяют, что особенность правда есть")
    location = models.CharField("Где в документе", max_length=100, blank=True, help_text="Например, «стр. 12»")
    source_url = models.URLField("Документ", max_length=500)
    checked_at = models.DateField("Дата проверки")
    status = models.CharField("Статус", max_length=10, choices=Status.choices, default=Status.PENDING)

    class Meta:
        verbose_name = "особенность конкурса"
        verbose_name_plural = "особенности конкурсов"
        ordering = ["status", "program"]
        constraints = [models.UniqueConstraint(fields=["program", "feature"], name="program_feature_unique")]

    def __str__(self):
        return f"{self.program} — {self.feature}"


class UniversityFeature(models.Model):
    """Особенность вуза целиком, когда в документе она не привязана к направлениям:
    «в университете есть военный учебный центр», «управление защиты государственной тайны»."""

    university = models.ForeignKey(
        "catalog.University", on_delete=models.CASCADE, related_name="features", verbose_name="Вуз",
    )
    feature = models.ForeignKey(Feature, on_delete=models.PROTECT, related_name="universities", verbose_name="Особенность")
    quote = models.TextField("Цитата", help_text="Дословно: по ней проверяют, что особенность правда есть")
    location = models.CharField("Где в документе", max_length=100, blank=True)
    source_url = models.URLField("Источник", max_length=500)
    checked_at = models.DateField("Дата проверки")
    status = models.CharField("Статус", max_length=10, choices=ProgramFeature.Status.choices,
                              default=ProgramFeature.Status.PENDING)

    class Meta:
        verbose_name = "особенность вуза"
        verbose_name_plural = "особенности вузов"
        ordering = ["status", "university"]
        constraints = [models.UniqueConstraint(fields=["university", "feature"], name="university_feature_unique")]

    def __str__(self):
        return f"{self.university} — {self.feature}"


class Partner(models.Model):
    """Компания или инициатива, с которой у вуза своя программа: Яндекс, Т-Банк, AI360…"""

    name = models.CharField("Название", max_length=200, unique=True)
    website = models.URLField("Сайт", blank=True)

    class Meta:
        verbose_name = "партнёр"
        verbose_name_plural = "партнёры"
        ordering = ["name"]

    def __str__(self):
        return self.name


class Partnership(models.Model):
    """Программа вуза вместе с партнёром, часто вне обычных факультетов:
    базовая кафедра компании, совместная программа, отдельный трек."""

    class Kind(models.TextChoices):
        BASE_DEPARTMENT = "base_department", "Базовая кафедра компании"
        JOINT_PROGRAM = "joint_program", "Совместная программа"
        TRACK = "track", "Трек / образовательная инициатива"
        OTHER = "other", "Другое"

    university = models.ForeignKey(
        "catalog.University", on_delete=models.CASCADE, related_name="partnerships", verbose_name="Вуз",
    )
    partner = models.ForeignKey(Partner, on_delete=models.PROTECT, related_name="partnerships", verbose_name="Партнёр")
    kind = models.CharField("Что это", max_length=20, choices=Kind.choices)
    title = models.CharField("Название у вуза", max_length=300, help_text="Как пишет вуз, например «Кафедра … Яндекса»")
    description = models.TextField("Описание", blank=True, help_text="Как поступить, с какого курса, что даёт")
    programs = models.ManyToManyField(
        "catalog.Program", blank=True, related_name="partnerships", verbose_name="Через какие конкурсы попасть",
    )
    url = models.URLField("Страница", max_length=500, blank=True)
    quote = models.TextField("Цитата", blank=True, help_text="Где партнёр упомянут на сайте вуза — дословно")
    source_url = models.URLField("Источник", max_length=500)
    checked_at = models.DateField("Дата проверки")
    status = models.CharField(
        "Статус", max_length=10, choices=ProgramFeature.Status.choices, default=ProgramFeature.Status.CONFIRMED,
        help_text="Найденное обходом сайта — «На проверке»: упоминание компании ещё не значит, что есть программа",
    )

    class Meta:
        verbose_name = "партнёрская программа"
        verbose_name_plural = "партнёрские программы"
        ordering = ["university", "title"]

    def __str__(self):
        return f"{self.title} ({self.university.short_name or self.university.name})"
