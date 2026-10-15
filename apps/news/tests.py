"""Тесты новостей: python manage.py test apps.news

Сайты вузов в тестах не трогаем: вместо скачивания подставляем
готовый текст (mock), чтобы тесты работали без интернета.
"""
from datetime import datetime, timedelta, timezone
from unittest import mock

from django.test import SimpleTestCase, TestCase
from django.urls import reverse

from apps.accounts.models import Favorite, User
from apps.catalog.models import University

from . import parsers, services
from .models import NewsItem, NewsSource

RSS = """<?xml version="1.0" encoding="UTF-8"?>
<rss version="2.0"><channel><title>Новости</title>
  <item>
    <title>День открытых дверей</title>
    <link>https://uni.ru/news/1/?utm_source=rss</link>
    <pubDate>Thu, 01 Oct 2026 10:00:00 +0300</pubDate>
    <description><![CDATA[<p>Приглашаем <b>абитуриентов</b>!</p>]]></description>
  </item>
  <item>
    <title>Новый корпус</title>
    <link>/news/2/</link>
  </item>
</channel></rss>""".encode()

ATOM = """<?xml version="1.0" encoding="utf-8"?>
<feed xmlns="http://www.w3.org/2005/Atom">
  <entry>
    <title>Олимпиада</title>
    <link rel="alternate" href="https://uni.ru/news/3/"/>
    <updated>2026-09-30T12:00:00Z</updated>
    <summary>Регистрация открыта</summary>
  </entry>
</feed>""".encode()

# Сокращённый ответ API Tilda с сайта ЦУ (cu.ru/news)
TILDA = """{"feeduid":"819618268991","feedtz":"Europe\\/Moscow","posts":[
  {"uid":"462909hdi1","directlink":"","date":"2026-09-29 09:00",
   "url":"https:\\/\\/cu.ru\\/tpost\\/462909hdi1-ot-korzini-pokupok-k-investitsiyam-kak-p",
   "title":"От корзины покупок к инвестициям: как потребительские привычки влияют на портфель",
   "descr":"Лаборатория инвестиционных исследований Центрального университета"},
  {"uid":"x","directlink":"https:\\/\\/other.ru\\/news","date":"","url":"https:\\/\\/cu.ru\\/tpost\\/x",
   "title":"Новость со ссылкой на другой сайт","descr":""}
],"total":163}"""

# Сокращённый ответ api.www.bmstu.ru/news
BMSTU = """{"total":"15970","limit":9,"offset":0,"items":[
  {"slug":"pervyi-kanal","title":"Первый канал рассказал, как в Бауманке учат инженеров через практику",
   "preview_text":" Корреспонденты рассказали, как устроено обучение.",
   "published_at":{"day":"2","month":"октября","year":"2026"},
   "page_url":"/news/pervyi-kanal"}
]}"""

HTML = """<html><body><div class="news">
  <div class="item"><a href="/news/4/">Приём документов</a><span class="date">2 октября 2026</span></div>
  <div class="item"><a href="/news/5/"><h3>Стипендии</h3></a><time datetime="2026-09-28">28.09</time></div>
  <div class="item">без ссылки — пропускаем</div>
</div></body></html>"""


class ParsersTests(SimpleTestCase):
    def test_rss(self):
        items = parsers.parse_feed(RSS, "https://uni.ru/rss/")
        self.assertEqual(len(items), 2)
        self.assertEqual(items[0]["url"], "https://uni.ru/news/1/")      # utm_ убран
        self.assertEqual(items[0]["summary"], "Приглашаем абитуриентов!")  # теги убраны
        self.assertEqual(items[0]["published_at"].date().isoformat(), "2026-10-01")
        self.assertEqual(items[1]["url"], "https://uni.ru/news/2/")      # относительная ссылка
        self.assertIsNone(items[1]["published_at"])

    def test_atom(self):
        [item] = parsers.parse_feed(ATOM)
        self.assertEqual(item["title"], "Олимпиада")
        self.assertEqual(item["published_at"], datetime(2026, 9, 30, 12, tzinfo=timezone.utc))

    def test_html(self):
        items = parsers.parse_html(HTML, "https://uni.ru/news/", ".news .item", date_selector=".date, time")
        self.assertEqual([i["title"] for i in items], ["Приём документов", "Стипендии"])
        self.assertEqual(items[0]["url"], "https://uni.ru/news/4/")
        self.assertEqual(items[0]["published_at"].date().isoformat(), "2026-10-02")
        self.assertEqual(items[1]["published_at"].date().isoformat(), "2026-09-28")

    def test_tilda(self):
        items = parsers.parse_tilda(TILDA)
        self.assertEqual(len(items), 2)
        self.assertEqual(items[0]["url"], "https://cu.ru/tpost/462909hdi1-ot-korzini-pokupok-k-investitsiyam-kak-p")
        # 09:00 по Москве = 06:00 UTC
        self.assertEqual(items[0]["published_at"].astimezone(timezone.utc), datetime(2026, 9, 29, 6, tzinfo=timezone.utc))
        self.assertEqual(items[1]["url"], "https://other.ru/news")  # directlink важнее
        self.assertIsNone(items[1]["published_at"])

    def test_block_is_link(self):
        # mirea.ru, mai.ru: блок новости — сама ссылка, полный заголовок в title
        html = """<div class="grid">
          <a title="РТУ МИРЭА обновляет визуальный образ" class="item" href="/news/obraz/">
            <div class="tags">#студентам</div><div class="body">РТУ МИРЭА обновляет…</div> 06.10.2026
          </a></div>"""
        [item] = parsers.parse_html(html, "https://www.mirea.ru/news/", ".grid .item", date_selector=".item")
        self.assertEqual(item["title"], "РТУ МИРЭА обновляет визуальный образ")
        self.assertEqual(item["url"], "https://www.mirea.ru/news/obraz/")
        self.assertEqual(item["published_at"].date().isoformat(), "2026-10-06")

    def test_soft_hyphens_removed(self):
        html = '<div class="n"><a href="/x"><h3 class="t">Учи&shy;тель го&shy;да</h3></a></div>'
        [item] = parsers.parse_html(html, "https://msu.ru", ".n", ".t")
        self.assertEqual(item["title"], "Учитель года")

    def test_json(self):
        [item] = parsers.parse_json(BMSTU, "https://bmstu.ru", "items", "title", "page_url",
                                    "published_at", "preview_text")
        self.assertEqual(item["url"], "https://bmstu.ru/news/pervyi-kanal")
        self.assertEqual(item["published_at"].date().isoformat(), "2026-10-02")
        self.assertEqual(item["summary"], "Корреспонденты рассказали, как устроено обучение.")

    def test_json_wrong_path(self):
        with self.assertRaises(ValueError):
            parsers.parse_json(BMSTU, "https://bmstu.ru", "news")

    def test_date_without_year(self):
        d = parsers.parse_date("30 сентября")
        self.assertEqual((d.month, d.day), (9, 30))
        d = parsers.parse_date("02.10")  # msu.ru
        self.assertEqual((d.month, d.day), (10, 2))
        self.assertLessEqual(d, datetime.now(timezone.utc) + timedelta(days=1))  # не в будущем

    def test_dates(self):
        for text, expected in [
            ("02.10.2026", "2026-10-02"),
            ("5 мая 2026", "2026-05-05"),
            ("12 марта 2026, 14:30", "2026-03-12"),
            ("2 окт 2026", "2026-10-02"),
            ("3 мар 2026", "2026-03-03"),
            ("вчера", None),
            ("15 минут назад", None),
        ]:
            d = parsers.parse_date(text)
            self.assertEqual(d.date().isoformat() if d else None, expected, text)


class CollectTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.uni = University.objects.create(name="Тестовый университет", slug="tu", city="Москва")
        cls.source = NewsSource.objects.create(university=cls.uni, url="https://uni.ru/rss/", is_active=True)

    @mock.patch.object(services, "fetch", return_value=RSS)
    def test_no_duplicates(self, _):
        self.assertEqual(services.collect(self.source), (2, 2))
        self.assertEqual(services.collect(self.source), (2, 0))  # второй запуск — ничего нового
        self.assertEqual(NewsItem.objects.filter(status="pending").count(), 2)  # ждут модерации

    @mock.patch.object(services, "fetch", side_effect=services.FetchError("таймаут"))
    def test_error_is_saved_and_others_continue(self, _):
        found, new, errors = services.collect_all(log=lambda *_: None)
        self.assertEqual(errors, 1)
        self.source.refresh_from_db()
        self.assertIn("таймаут", self.source.last_error)

    @mock.patch.object(services, "fetch", return_value=RSS)
    def test_feed_for_user(self, _):
        self.source.auto_publish = True
        self.source.save()
        services.collect(self.source)
        other = University.objects.create(name="Другой", slug="other", city="Казань")
        NewsItem.objects.create(source=self.source, university=other, title="Чужая", url="https://x.ru/1",
                                url_hash="x", status="published")
        user = User.objects.create_user("a@a.ru", "pass12345")
        Favorite.objects.create(user=user, university=self.uni)
        titles = [n.title for n in services.feed_for_user(user)]
        self.assertEqual(sorted(titles), ["День открытых дверей", "Новый корпус"])


class LatestMixedTests(TestCase):
    """Бегущая лента главной: новости разных вузов, не больше двух от одного, только опубликованные."""

    @classmethod
    def setUpTestData(cls):
        now = datetime(2026, 10, 1, tzinfo=timezone.utc)
        cls.unis = [University.objects.create(name=f"Вуз {n}", slug=f"u{n}", city="Томск") for n in range(3)]
        for n, uni in enumerate(cls.unis):
            source = NewsSource.objects.create(university=uni, url=f"https://u{n}.ru/rss/")
            for k in range(4):
                NewsItem.objects.create(
                    source=source, university=uni, title=f"Новость {n}-{k}", url=f"https://u{n}.ru/{k}", url_hash=f"h{n}{k}",
                    status="published", published_at=now - timedelta(days=k, hours=n))
        source = NewsSource.objects.create(university=cls.unis[0], url="https://hidden.ru/rss/")
        NewsItem.objects.create(source=source, university=cls.unis[0], title="Скрытая", url="https://hidden.ru/1",
                                url_hash="hid", status="pending", published_at=now)

    def test_two_per_university_alternating_no_unpublished(self):
        items = services.latest_mixed(limit=12)
        self.assertEqual(len(items), 6)  # три вуза по две
        self.assertNotIn("Скрытая", [i.title for i in items])
        self.assertEqual(len({i.university_id for i in items[:3]}), 3)  # сначала по одной от каждого вуза
        self.assertEqual(len({i.university_id for i in items[3:]}), 3)

    def test_limit(self):
        self.assertEqual(len(services.latest_mixed(limit=4)), 4)

    def test_guide_shows_news_list(self):
        """Новости вузов в гайде — строками (бегущей ленты больше нет)."""
        response = self.client.get(reverse("guide"))
        self.assertContains(response, "guide-news")
        self.assertNotContains(response, "ticker")
        self.assertContains(response, "Новость 0-0")
        # Новость ведёт не на сайт вуза, а на вкладку «Новости» его страницы у нас
        self.assertContains(response, reverse("university_detail", args=["u0"]) + "#news")
        self.assertNotContains(response, "https://u0.ru/0")

    def test_guide_without_news_has_no_news_block(self):
        NewsItem.objects.all().delete()
        self.assertNotContains(self.client.get(reverse("guide")), "guide-news")


class UniversityNewsTabTests(TestCase):
    fixtures = ["quiz"]

    def test_only_published_news_on_page(self):
        uni = University.objects.create(name="Тестовый университет", slug="tu", city="Москва")
        source = NewsSource.objects.create(university=uni, url="https://uni.ru/rss/")
        for title, status in [("Видна", "published"), ("На проверке", "pending"), ("Скрыта", "hidden")]:
            NewsItem.objects.create(source=source, university=uni, title=title, url=f"https://uni.ru/{status}",
                                    url_hash=status, status=status)
        response = self.client.get(reverse("university_detail", args=[uni.slug]))
        self.assertContains(response, 'href="#news"')
        self.assertContains(response, "Видна")
        self.assertNotContains(response, "На проверке")
        self.assertNotContains(response, "Скрыта")
