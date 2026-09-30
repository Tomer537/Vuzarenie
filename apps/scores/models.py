from django.db import models


class PassingScore(models.Model):
    class PlaceType(models.TextChoices):
        BUDGET = "budget", "Бюджет"
        PAID = "paid", "Платное"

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
    source_url = models.URLField("Источник")
    checked_at = models.DateField("Дата проверки")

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