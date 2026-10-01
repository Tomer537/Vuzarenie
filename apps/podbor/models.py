from django.conf import settings
from django.core.validators import MaxValueValidator
from django.db import models


class ExamScore(models.Model):
    """Балл ЕГЭ пользователя по одному предмету: точный или предполагаемый.

    Баллы гостя лежат в сессии (см. services.EXAMS_SESSION_KEY) и при входе
    переносятся сюда.
    """

    user = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.CASCADE,
        related_name="exam_scores", verbose_name="Пользователь",
    )
    subject = models.ForeignKey(
        "scores.Subject", on_delete=models.PROTECT, related_name="+",
        limit_choices_to={"is_ege": True}, verbose_name="Предмет",
    )
    score = models.PositiveSmallIntegerField("Балл", validators=[MaxValueValidator(100)])
    is_estimate = models.BooleanField(
        "Предполагаемый", default=True,
        help_text="Галочка снята — это настоящий результат ЕГЭ.",
    )
    updated_at = models.DateTimeField("Изменено", auto_now=True)

    class Meta:
        verbose_name = "балл ЕГЭ"
        verbose_name_plural = "баллы ЕГЭ"
        ordering = ["user", "subject__order"]
        constraints = [
            models.UniqueConstraint(fields=["user", "subject"], name="unique_exam_per_user_subject"),
        ]

    def __str__(self):
        return f"{self.user} · {self.subject} · {self.score}"


class SavedProgram(models.Model):
    """«Мой список»: программы, куда пользователь думает подавать документы.

    Лайк — это «нравится вуз», а список — конкретные программы с шансами.
    """

    user = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.CASCADE,
        related_name="saved_programs", verbose_name="Пользователь",
    )
    program = models.ForeignKey(
        "catalog.Program", on_delete=models.CASCADE,
        related_name="saved_by", verbose_name="Программа",
    )
    created_at = models.DateTimeField("Добавлено", auto_now_add=True)

    class Meta:
        verbose_name = "программа в списке"
        verbose_name_plural = "мой список"
        ordering = ["-created_at"]
        constraints = [
            models.UniqueConstraint(fields=["user", "program"], name="unique_saved_program_per_user"),
        ]

    def __str__(self):
        return f"{self.user} → {self.program}"
