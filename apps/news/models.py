from django.db import models


class NewsSource(models.Model):
    """Откуда брать новости вуза: RSS-лента или HTML-страница раздела «Новости»."""

    class Kind(models.TextChoices):
        RSS = "rss", "RSS / Atom"
        HTML = "html", "HTML-страница"
        TILDA = "tilda", "Tilda (Потоки)"
        JSON = "json", "JSON API"

    university = models.ForeignKey(
        "catalog.University",
        on_delete=models.CASCADE,
        related_name="news_sources",
        verbose_name="Вуз",
    )
    kind = models.CharField("Тип", max_length=10, choices=Kind.choices, default=Kind.RSS)
    url = models.URLField(
        "Адрес ленты или страницы", max_length=500,
        help_text="Для Tilda и JSON — адрес запроса из вкладки «Сеть» браузера.",
    )
    link_base = models.URLField(
        "Начало ссылок", max_length=200, blank=True,
        help_text="Если ссылки на новости короткие (/news/…), к чему их приклеить. "
                  "Например https://bmstu.ru. Пусто — к адресу источника.",
    )

    # Где лежат части новости. Для HTML — CSS-селекторы («.news-item», «h3»),
    # для JSON — имена полей («items», «title», можно с точками: «data.title»).
    item_selector = models.CharField(
        "Блок новости / список", max_length=200, blank=True,
        help_text="HTML: CSS-селектор одной новости. JSON: поле со списком новостей (пусто — весь ответ список).",
    )
    title_selector = models.CharField(
        "Заголовок", max_length=200, blank=True,
        help_text="HTML: внутри блока, пусто — текст первой ссылки. JSON: поле, пусто — title.",
    )
    link_selector = models.CharField(
        "Ссылка", max_length=200, blank=True,
        help_text="HTML: внутри блока, пусто — первая <a>. JSON: поле, пусто — url.",
    )
    date_selector = models.CharField(
        "Дата", max_length=200, blank=True,
        help_text="HTML: внутри блока, пусто — тег <time>. JSON: поле, пусто — без даты.",
    )
    summary_selector = models.CharField("Анонс", max_length=200, blank=True, help_text="Необязательно.")

    is_active = models.BooleanField("Включён", default=False, help_text="Сборщик обходит только включённые источники.")
    auto_publish = models.BooleanField(
        "Публиковать сразу", default=False,
        help_text="Для проверенных источников: новости попадают в ленту без модерации.",
    )

    as_browser = models.BooleanField(
        "Представляться браузером", default=False,
        help_text="Только если сайт обрывает соединение с нашим ботом. Обычно не нужно.",
    )

    # Служебное: заполняет сборщик
    last_checked_at = models.DateTimeField("Последняя проверка", null=True, blank=True)
    last_error = models.TextField("Последняя ошибка", blank=True)
    created_at = models.DateTimeField("Добавлен", auto_now_add=True)

    class Meta:
        verbose_name = "источник новостей"
        verbose_name_plural = "источники новостей"
        ordering = ["university__name"]
        constraints = [
            models.UniqueConstraint(fields=["url"], name="news_source_unique_url"),
        ]

    def __str__(self):
        return f"{self.university} — {self.get_kind_display()}"


class NewsItem(models.Model):
    class Status(models.TextChoices):
        PENDING = "pending", "Не проверено"
        PUBLISHED = "published", "Опубликовано"
        HIDDEN = "hidden", "Скрыто"

    source = models.ForeignKey(NewsSource, on_delete=models.CASCADE, related_name="items", verbose_name="Источник")
    # Вуз дублируется из источника: так проще и быстрее выбирать «новости избранных вузов»
    university = models.ForeignKey(
        "catalog.University", on_delete=models.CASCADE, related_name="news", verbose_name="Вуз",
    )
    title = models.CharField("Заголовок", max_length=500)
    url = models.URLField("Ссылка", max_length=1000)
    url_hash = models.CharField("Хеш ссылки", max_length=64, unique=True, editable=False)
    published_at = models.DateTimeField("Дата публикации", null=True, blank=True)
    summary = models.TextField("Анонс", blank=True)
    status = models.CharField("Статус", max_length=10, choices=Status.choices, default=Status.PENDING)
    created_at = models.DateTimeField("Собрано", auto_now_add=True)

    class Meta:
        verbose_name = "новость"
        verbose_name_plural = "новости"
        # Новые сверху; у новостей без даты берём время, когда мы их собрали
        ordering = [models.F("published_at").desc(nulls_last=True), "-created_at"]
        indexes = [models.Index(fields=["university", "status", "-published_at"])]

    def __str__(self):
        return self.title
