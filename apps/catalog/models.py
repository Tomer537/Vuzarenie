from django.db import models


class University(models.Model):
    name = models.CharField("Название", max_length=255)
    short_name = models.CharField("Сокращение", max_length=50, blank=True)
    slug = models.SlugField("Адрес", unique=True)
    city = models.CharField("Город", max_length=100)
    website = models.URLField("Сайт", blank=True)
    description = models.TextField("Описание", blank=True)

    class Meta:
        verbose_name = "вуз"
        verbose_name_plural = "вузы"
        ordering = ["name"]

    def __str__(self):
        return self.name