from django.conf import settings
from django.db import models


class Comment(models.Model):
    class Status(models.TextChoices):
        PUBLISHED = "published", "Опубликован"
        HIDDEN = "hidden", "Скрыт"
        DELETED = "deleted", "Удалён автором"  # остаётся заглушкой, если на него ответили

    user = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.CASCADE,
        related_name="comments", verbose_name="Пользователь",
    )
    university = models.ForeignKey(
        "catalog.University", on_delete=models.CASCADE,
        related_name="comments", verbose_name="Вуз",
    )
    # Ответ на другой комментарий. Вложенность одна: ответ на ответ
    # прикрепляется к исходному комментарию (см. views.add_comment).
    parent = models.ForeignKey(
        "self", on_delete=models.CASCADE, null=True, blank=True,
        related_name="replies", verbose_name="Ответ на",
    )
    text = models.TextField("Текст", max_length=1000)
    status = models.CharField(
        "Статус", max_length=10,
        choices=Status.choices, default=Status.PUBLISHED,  # публикуем сразу, команда может скрыть
    )
    created_at = models.DateTimeField("Дата", auto_now_add=True)
    edited_at = models.DateTimeField("Изменён", null=True, blank=True)

    class Meta:
        verbose_name = "комментарий"
        verbose_name_plural = "комментарии"
        ordering = ["-created_at"]  # новые сверху

    def __str__(self):
        return f"{self.author_name} → {self.university}: {self.text[:40]}"

    @property
    def author_name(self):
        return self.user.display_name
