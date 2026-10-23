"""Тесты сбора данных: python manage.py test apps.sources

Сайты вузов не трогаем: страницы — маленькие копии настоящих (bmstu.ru, октябрь 2026).
"""
import csv
import json
import tempfile
from datetime import date
from decimal import Decimal
from io import StringIO
from unittest import mock
from pathlib import Path

from django.core.management import call_command
from django.test import SimpleTestCase, TestCase

from apps.catalog.models import Direction, Faculty, Program, Track, University
from apps.scores.models import PassingScore, Subject

from . import bmstu, crawler, exams, features, groups, pdfresults, scoretables, sveden, tables
from .models import Feature, Partner, Partnership, ProgramFeature, UniversityFeature


def next_page(state):
    """HTML страницы на Next.js: всё содержимое — JSON в __NEXT_DATA__."""
    data = {"props": {"initialState": state}, "page": "/typical"}
    return f'<html><body><script id="__NEXT_DATA__" type="application/json">{json.dumps(data, ensure_ascii=False)}</script></body></html>'


def points_page(rows, statistics=("ОК", "Средний балл", "ПО")):
    block = {
        "properties": {"sub_type": "oldPoints"},
        "thead": {"lastYear": 2026, "countYears": 2, "statistics": list(statistics)},
        "content": rows,
    }
    return next_page({"typical": {"data": {"universalBlock": {"UB-380": block}}}})


POINTS = points_page([
    ["10.05.01 Компьютерная безопасность", "ИУ8", "290", "294", "183", "275", "282.1", "206"],
    ["10.05.03 Информационная безопасность автоматизированных систем", "ИУ8", "*", "*", "229", "н/д", "н/д", "н/д"],
    ["27.03.05 Инноватика", "ИБМ", "280", "287,2", "-", "267", "277,18", "нет"],
    ["13.03.02 Электроэнергетика", "ФН7", "—", "—", "—", "250", "260", "200"],
])

TABLE = """
<p>Образовательные программы высшего образования - пилотный проект (Свернуть/развернуть)</p>
<table>
 <tr><td rowspan="2">Код и наименование</td><td>Направленность (профиль)</td><td>Код в ЭУ</td><td>Кафедра</td>
     <td>Форма обучения</td><td>Нормативный срок обучения</td><td>Описание</td></tr>
 <tr itemprop="eduOp">
  <td><span itemprop="eduCode">10.05.01</span> <span itemprop="eduName">Компьютерная безопасность</span></td>
  <td itemprop="eduProf">Анализ безопасности (отраслевая)</td><td itemprop="eduCode">10.05.01-02</td>
  <td itemprop="eduLevel">ИУ8</td><td itemprop="eduForm">очная</td><td itemprop="learningTerm">6 лет</td>
  <td><a itemprop="educationPlan" href="http://195.19.40.226/uchplan/plan/УП/10.05.01-02 ИУ8.pdf">УП</a></td>
 </tr>
 <tr itemprop="eduOp">
  <td><span itemprop="eduCode">27.03.05</span> <span itemprop="eduName">Инноватика</span></td>
  <td itemprop="eduProf">Управление инновациями</td><td itemprop="eduCode">27.03.05-10</td>
  <td itemprop="eduLevel">ИБМ3</td><td itemprop="eduForm">очная</td><td itemprop="learningTerm">5 лет</td><td></td>
 </tr>
</table>
<p>Образовательные программы высшего образования - программы специалитета (Свернуть/развернуть)</p>
<table>
 <tr><td>Код и наименование</td><td>Направленность (профиль)</td><td>Код в ЭУ</td><td>Кафедра</td></tr>
 <tr itemprop="eduOp">
  <td><span itemprop="eduCode">10.05.01</span> <span itemprop="eduName">Компьютерная безопасность</span></td>
  <td itemprop="eduProf">Анализ безопасности (адаптационный план №1)</td><td itemprop="eduCode">10.05.01/62</td>
  <td itemprop="eduLevel">ИУ8-Ц</td><td itemprop="eduForm">очная</td><td itemprop="learningTerm">6 лет 10 месяцев</td>
 </tr>
 <tr itemprop="eduOp">
  <td><span itemprop="eduCode">09.02.01</span> <span itemprop="eduName">Компьютерные системы</span></td>
  <td itemprop="eduProf">СПО — не наш приём</td><td itemprop="eduCode">09.02.01/00</td><td itemprop="eduLevel"></td>
 </tr>
</table>
"""
# Бауманка отдаёт таблицы HTML-строкой внутри JSON
EDUCATION = next_page({"typical": {"data": {"content": [{}, {"data": {"text": TABLE}}]}}})


class PointsParserTests(SimpleTestCase):
    def test_scores_avg_and_marks(self):
        page = bmstu.parse_points(POINTS)
        self.assertEqual(page["years"], [2026, 2025])
        ib, ib3, innov, fn7 = page["competitions"]
        self.assertEqual((ib["direction"], ib["department"]), ("10.05.01", "ИУ8"))
        self.assertEqual(ib["scores"][2026], {
            "budget": 290, "budget_mark": "", "avg": Decimal("294.00"), "paid": 183, "paid_mark": "",
        })
        # «*» — все места заняли льготники; «н/д» — ничего
        self.assertEqual(ib3["scores"][2026]["budget"], None)
        self.assertEqual(ib3["scores"][2026]["budget_mark"], "benefit")
        self.assertEqual(ib3["scores"][2025], {"budget": None, "budget_mark": "", "avg": None, "paid": None, "paid_mark": ""})
        # Конкурс на весь факультет, средний с запятой, «-» и «нет»
        self.assertEqual(innov["department"], "ИБМ")
        self.assertEqual(innov["scores"][2026]["avg"], Decimal("287.20"))
        self.assertEqual(innov["scores"][2026]["paid_mark"], "not_filled")
        self.assertEqual(innov["scores"][2025]["paid_mark"], "no_places")

    def test_unknown_sign_is_not_guessed(self):
        page = bmstu.parse_points(POINTS)
        fn7 = page["competitions"][3]["scores"][2026]
        self.assertEqual((fn7["budget"], fn7["budget_mark"], fn7["avg"]), (None, "", None))  # «—» нет в легенде
        self.assertTrue(any("ФН7, 2026, ОК: «—»" in w for w in page["warnings"]))

    def test_changed_columns_stop_parser(self):
        with self.assertRaises(bmstu.PageError):
            bmstu.parse_points(points_page([], statistics=("ОК", "ПО", "Средний балл")))
        with self.assertRaises(bmstu.PageError):
            bmstu.parse_points("<html>не та страница</html>")


class SvedenParserTests(SimpleTestCase):
    def test_programs_from_json_embedded_tables(self):
        rows = sveden.education_programs(EDUCATION)
        self.assertEqual(len(rows), 4)
        first = rows[0]
        self.assertEqual(first["section"], "пилотный проект")
        self.assertEqual((first["direction"], first["code"], first["department"]), ("10.05.01", "10.05.01-02", "ИУ8"))
        self.assertEqual(first["name"], "Анализ безопасности (отраслевая)")
        self.assertEqual(first["duration"], "6 лет")
        self.assertTrue(first["plan_url"].endswith("10.05.01-02 ИУ8.pdf"))
        self.assertEqual(rows[2]["section"], "программы специалитета")

    def test_bmstu_tracks_flags(self):
        tracks = bmstu.tracks(sveden.education_programs(EDUCATION))
        self.assertEqual([t["code"] for t in tracks], ["10.05.01-02", "27.03.05-10", "10.05.01/62"])  # без СПО
        pilot, innov, adapted = tracks
        self.assertTrue(pilot["is_pilot"] and pilot["is_industry"] and not pilot["is_adapted"])
        self.assertEqual(innov["faculty"], "ИБМ")
        self.assertEqual(adapted["department"], "ИУ8")  # «ИУ8-Ц» → кафедра ИУ8
        self.assertTrue(adapted["is_adapted"] and not adapted["is_pilot"])


class FeatureSearchTests(SimpleTestCase):
    def test_secrecy_with_codes(self):
        text = ("10. Общие положения.\nПри приёме на обучение по специальностям 10.05.01, 10.05.03 "
                "проводится оформление допуска к сведениям, составляющим государственную тайну.")
        [found] = features.find([("стр. 4", text)])
        self.assertEqual(found["feature"], "secrecy")  # две фразы рядом — одна находка
        self.assertEqual(found["codes"], ["10.05.01", "10.05.03"])
        self.assertEqual(found["location"], "стр. 4")
        self.assertIn("государственную тайну", found["quote"])

    def test_other_features_and_no_false_hits(self):
        found = features.find([("", "В университете работает военный учебный центр. Допуск к экзамену — по паспорту.")])
        self.assertEqual([f["feature"] for f in found], ["military"])
        self.assertEqual(found[0]["codes"], [])

    def test_military_double_degree_international(self):
        text = ("09.03.04 Программная инженерия. Студенты проходят военную подготовку на военной кафедре. "
                "Есть программа двойного диплома с Политехническим университетом Милана "
                "и семестр обучения за рубежом.")
        found = {f["feature"]: f for f in features.find([("", text)])}
        self.assertEqual(set(found), {"military", "double_degree", "international"})
        self.assertEqual(found["double_degree"]["codes"], ["09.03.04"])

    def test_no_false_hits_on_similar_words(self):
        text = "Международные олимпиады, военно-патриотический клуб, диплом победителя, зарубежные СМИ о нас."
        self.assertEqual(features.find([("", text)]), [])

    def test_html_document(self):
        pages = features.document_pages("<p>Целевое обучение: 24.05.01</p>".encode(), "rules.html")
        self.assertEqual(features.find(pages)[0]["codes"], ["24.05.01"])


class ParseBmstuCommandTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.uni = University.objects.create(name="МГТУ им. Н. Э. Баумана", short_name="МГТУ", slug="bmstu", city="Москва")
        cls.iu = Faculty.objects.create(university=cls.uni, short_name="ИУ", name="Информатика и системы управления")
        cls.ibm = Faculty.objects.create(university=cls.uni, short_name="ИБМ", name="Инженерный бизнес и менеджмент")
        for code, name in [("10.05.01", "Компьютерная безопасность"), ("10.05.03", "Информационная безопасность АС"),
                           ("27.03.05", "Инноватика"), ("13.03.02", "Электроэнергетика")]:
            Direction.objects.create(code=code, name=name)
        cls.ib = Program.objects.create(
            university=cls.uni, direction=Direction.objects.get(code="10.05.01"), faculty=cls.iu,
            department="ИУ8 - Информационная безопасность",
        )
        # Старый балл из ИИ-таблицы, на сайте 2025 другой
        PassingScore.objects.create(program=cls.ib, year=2025, place_type="budget", score=270,
                                    source_url="https://vuzopedia.ru", checked_at="2026-10-01")
        cls.old = Program.objects.create(
            university=cls.uni, direction=Direction.objects.get(code="27.03.05"), faculty=cls.ibm,
            department="ИБМ2 - Экономика и организация производства",
        )

    def run_command(self, *args):
        with tempfile.NamedTemporaryFile("w", suffix=".html") as points, \
                tempfile.NamedTemporaryFile("w", suffix=".html") as education:
            points.write(POINTS)
            points.flush()
            education.write(EDUCATION)
            education.flush()
            out = StringIO()
            call_command("parse_bmstu", "--points", points.name, "--education", education.name, *args, stdout=out)
            return out.getvalue()

    def test_sync(self):
        out = self.run_command()
        score = self.ib.scores.get(year=2025, place_type="budget")
        self.assertEqual((score.score, score.avg_score, score.source_url), (275, Decimal("282.10"), bmstu.POINTS_URL))
        self.assertIn("10.05.01 ИУ8, 2025, бюджет: было 270, стало 275", out)

        # Новые конкурсы: ИУ8 на 10.05.03 (полное название кафедры — как у соседнего конкурса), ИБМ на весь факультет
        ib3 = Program.objects.get(direction__code="10.05.03")
        self.assertEqual((ib3.department, ib3.faculty), ("ИУ8 - Информационная безопасность", self.iu))
        self.assertEqual(ib3.scores.get(year=2026, place_type="budget").mark, "benefit")
        innov = Program.objects.get(direction__code="27.03.05", department="ИБМ")
        self.assertEqual(innov.faculty, self.ibm)
        self.assertEqual(innov.scores.get(year=2026, place_type="paid").mark, "not_filled")

        # Старый конкурс ИБМ2 не удалён, но попал в отчёт
        self.assertTrue(Program.objects.filter(pk=self.old.pk).exists())
        self.assertIn("27.03.05 ИБМ2 - Экономика", out)

        # Программы: ИБМ3 — в конкурс факультета, адаптационный план — в конкурс ИУ8
        self.assertEqual(Track.objects.get(code="27.03.05-10").program, innov)
        self.assertEqual(sorted(self.ib.tracks.values_list("code", flat=True)), ["10.05.01-02", "10.05.01/62"])
        self.assertTrue(Track.objects.get(code="10.05.01/62").is_adapted)
        self.assertIn("%20", Track.objects.get(code="10.05.01-02").plan_url)  # пробел в ссылке закодирован

    def test_second_run_changes_nothing_and_dry_run_saves_nothing(self):
        self.run_command("--dry-run")
        self.assertFalse(Track.objects.exists())
        self.assertEqual(self.ib.scores.get(year=2025).score, 270)
        self.run_command()
        counts = (Program.objects.count(), PassingScore.objects.count(), Track.objects.count())
        out = self.run_command()
        self.assertEqual((Program.objects.count(), PassingScore.objects.count(), Track.objects.count()), counts)
        self.assertIn("новых 0", out)


class FindFeaturesCommandTests(TestCase):
    def test_candidates_wait_for_human(self):
        uni = University.objects.create(name="МГТУ", slug="bmstu", city="Москва")
        program = Program.objects.create(university=uni, direction=Direction.objects.create(code="10.05.01", name="КБ"))
        html = "<p>По специальности 10.05.01 оформляется допуск к сведениям, составляющим государственную тайну.</p>"
        with tempfile.NamedTemporaryFile("w", suffix=".html") as f:
            f.write(html)
            f.flush()
            call_command("find_features", "bmstu", "https://bmstu.ru/rules.pdf", "--file", f.name, stdout=StringIO())
            pf = ProgramFeature.objects.get(program=program)
            self.assertEqual((pf.feature.code, pf.status), ("secrecy", "pending"))
            self.assertIn("государственную тайну", pf.quote)

            # Человек отклонил — повторный запуск не возвращает «на проверку»
            pf.status = ProgramFeature.Status.REJECTED
            pf.save()
            call_command("find_features", "bmstu", "https://bmstu.ru/rules.pdf", "--file", f.name, stdout=StringIO())
            pf.refresh_from_db()
            self.assertEqual(pf.status, "rejected")

    def test_features_dictionary_matches_rules(self):
        self.assertEqual(set(Feature.objects.values_list("code", flat=True)), set(features.RULES))


ADMISSION = """
<p>Информация о результатах приема</p>
<table itemprop="eduPriemEl">
 <tr><td rowspan="2">Код и наименование</td><td rowspan="2">Уровень</td><td rowspan="2">Формы</td>
     <td colspan="4">Результаты приёма</td><td rowspan="2">Средняя сумма</td></tr>
 <tr><td>федеральный</td><td>субъекта</td><td>местный</td><td>договоры</td></tr>
 <tr><td>09.02.01 Компьютерные системы</td><td>СПО</td><td>очная</td><td>20</td><td>-</td><td>-</td><td>30</td><td>4,5/3,8</td></tr>
 <tr><td>10.05.01 Компьютерная безопасность</td><td>Высшее образование - специалитет</td><td>очная</td>
     <td>18</td><td>-</td><td>-</td><td>25</td><td>90,7/71,1</td></tr>
 <tr><td>38.03.01 Экономика</td><td>Высшее образование - бакалавриат</td><td>очная</td>
     <td>-</td><td>-</td><td>-</td><td>90</td><td>0/225,3</td></tr>
</table>
<p>Трудоустройство: <a itemprop="eduGraduateJob" href="/upload/job.pdf">Информация о трудоустройстве</a></p>
"""


class StandardSectionsTests(SimpleTestCase):
    def test_admission_results(self):
        rows = sveden.admission_results(ADMISSION)
        self.assertEqual([r["direction"] for r in rows], ["10.05.01", "38.03.01"])  # без СПО
        self.assertEqual((rows[0]["federal"], rows[0]["paid"], rows[0]["avg_budget"], rows[0]["avg_paid"]),
                         ("18", "25", "90.7", "71.1"))
        self.assertEqual((rows[1]["avg_budget"], rows[1]["avg_paid"]), ("", "225.3"))  # 0 — бюджетных не было

    def test_documents(self):
        [doc] = sveden.documents(ADMISSION, "https://uni.ru/sveden/education/")
        self.assertEqual((doc["kind"], doc["url"]), ("eduGraduateJob", "https://uni.ru/upload/job.pdf"))


class TablesTests(SimpleTestCase):
    def test_spans_are_unfolded(self):
        [table] = tables.find_tables(ADMISSION)
        self.assertEqual(table["title"], "Информация о результатах приема")
        self.assertEqual(table["rows"][0][3:7], ["Результаты приёма"] * 4)  # colspan
        self.assertEqual(table["rows"][1][:3], ["Код и наименование", "Уровень", "Формы"])  # rowspan
        self.assertEqual(table["rows"][1][3], "федеральный")
        self.assertEqual(table["codes"], 2)

    def test_table_hidden_in_json(self):
        [table] = tables.find_tables(POINTS)
        self.assertEqual(len(table["rows"]), 2 + 4)  # две строки шапки из thead + 4 конкурса
        self.assertEqual(table["rows"][0][2:5], ["2026", "2026", "2026"])
        self.assertEqual(table["rows"][1][2:5], ["ОК", "Средний балл", "ПО"])
        self.assertEqual(table["rows"][2][:3], ["10.05.01 Компьютерная безопасность", "ИУ8", "290"])


class VuzScanCommandTests(SimpleTestCase):
    def test_everything_into_one_folder(self):
        with tempfile.TemporaryDirectory() as tmp:
            files = []
            for name, text in [("education.html", EDUCATION), ("points.html", POINTS),
                               ("rules.html", "<p>Направление 10.05.01: допуск к сведениям, составляющим "
                                              "государственную тайну.</p>")]:
                path = Path(tmp) / name
                path.write_text(text, encoding="utf-8")
                files += ["--file", str(path)]
            out = StringIO()
            call_command("vuz_scan", "uni.ru", *files, "--out", tmp, stdout=out)
            [folder] = (Path(tmp) / "uni.ru").iterdir()

            with open(folder / "programs.csv", encoding="utf-8-sig") as f:
                programs = list(csv.DictReader(f))
            self.assertEqual(len(programs), 4)
            self.assertTrue(programs[0]["plan_url"].startswith("http://195.19.40.226/"))
            with open(folder / "page1_table1.csv", encoding="utf-8-sig") as f:
                self.assertEqual(list(csv.reader(f))[2][1], "ИУ8")  # после двух строк шапки
            # Сохранённую страницу без «Образования» и без PDF считаем обычной страницей
            self.assertTrue((folder / "page2.html").exists())
            self.assertTrue((folder / "education.html").exists())
            self.assertIn("программ 4", out.getvalue())
            with open(folder / "features.csv", encoding="utf-8-sig") as f:
                [found] = list(csv.DictReader(f))
            self.assertEqual((found["feature"], found["codes"]), ("secrecy", "10.05.01"))


# Выдуманный сайт вуза: адрес → страница
SITE = {
    "https://uni.ru/": """<a href="/news/1">Новость</a> <a href="/about">О вузе</a>
        <a href="/abitur/">Абитуриентам</a> <a href="https://priem.uni.ru/points">Проходные баллы</a>
        <a href="https://other.ru/">Чужой сайт</a> <a href="/photo.jpg">Фото</a>
        <a href="https://do.uni.ru/courses">Курсы для взрослых</a>""",
    "https://uni.ru/sveden/education/": EDUCATION,
    "https://uni.ru/robots.txt": "User-agent: *\nDisallow: /private/",
    "https://uni.ru/sitemap.xml": """<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">
        <url><loc>https://uni.ru/kafedra-yandex</loc></url><url><loc>https://uni.ru/private/x</loc></url></urlset>""",
    "https://uni.ru/abitur/": """<a href="/docs/pravila_priema.pdf">Правила приёма</a> <a href="/docs/menu.pdf">Меню столовой</a>""",
    "https://priem.uni.ru/points": POINTS,
    "https://uni.ru/kafedra-yandex": "<p>Базовая кафедра Яндекса: направление 01.03.02. Трек AI360.</p>",
    "https://uni.ru/about": "<p>О вузе</p>",
    "https://uni.ru/news/1": "<p>Новость</p>",
}


def fake_fetch(url, as_browser=False, **kwargs):
    if url == "https://uni.ru/docs/pravila_priema.pdf":
        return b"%PDF-1.4 not a real pdf"
    if url not in SITE:
        raise OSError("404")
    return SITE[url].encode()


class CrawlerTests(SimpleTestCase):
    def test_finds_useful_pages_first_and_skips_noise(self):
        result = crawler.crawl("uni.ru", fake_fetch, limit=50)
        urls = [p["url"] for p in result["pages"]]
        self.assertIn("https://priem.uni.ru/points", urls)        # поддомен вуза
        self.assertIn("https://uni.ru/kafedra-yandex", urls)      # из sitemap.xml
        self.assertNotIn("https://uni.ru/news/1", urls)           # новости пропускаем
        self.assertNotIn("https://uni.ru/private/x", urls)        # запрещено в robots.txt
        self.assertEqual(result["robots_blocked"], ["https://uni.ru/private/x"])
        self.assertFalse(any("other.ru" in u or u.endswith(".jpg") or "do.uni.ru" in u for u in urls))
        # Интересное раньше неинтересного
        self.assertLess(urls.index("https://priem.uni.ru/points"), urls.index("https://uni.ru/about"))
        # Документ — только похожий на правила приёма
        self.assertEqual([d["url"] for d in result["docs"]], ["https://uni.ru/docs/pravila_priema.pdf"])

    def test_sveden_found_by_link_text_on_other_path(self):
        # МФТИ: раздел «Сведения» не в /sveden/, а в /vikon/sveden/ — находим по тексту ссылки с главной
        site = {
            "https://uni.ru/": '<a href="/news/">Новости</a> <a href="/vikon/sveden/">Сведения об образовательной организации</a>',
            "https://uni.ru/vikon/sveden/": '<a href="/vikon/sveden/education/">Образование</a>',
            "https://uni.ru/vikon/sveden/education/": EDUCATION,
        }
        result = crawler.crawl("uni.ru", lambda url, **kw: site[url].encode() if url in site else (_ for _ in ()).throw(OSError()),
                               limit=4, respect_robots=False)
        self.assertIn("https://uni.ru/vikon/sveden/education/", [p["url"] for p in result["pages"]])

    def test_limit(self):
        self.assertEqual(len(crawler.crawl("uni.ru", fake_fetch, limit=2)["pages"]), 2)

    def test_start_pages_go_first(self):
        result = crawler.crawl("uni.ru", fake_fetch, limit=2, start=["https://uni.ru/about"])
        self.assertIn("https://uni.ru/about", [p["url"] for p in result["pages"]])

    def test_menu_links_from_next_json(self):
        html = next_page({"header": {"data": [{"title": "Проходные баллы", "url": "/bachelor/previous_points"}]}})
        self.assertIn(("https://uni.ru/bachelor/previous_points", "Проходные баллы"), crawler.links(html, "https://uni.ru/"))

    def test_partners(self):
        text = "Базовая кафедра Яндекса, направление 01.03.02. Трек AI360. Стажировка в Яндексе."
        found = {f["feature"]: f for f in features.find_partners([("", text)])}
        self.assertEqual(set(found), {"базовая кафедра", "Яндекс", "AI360"})
        self.assertEqual((found["Яндекс"]["count"], found["Яндекс"]["codes"]), (2, ["01.03.02"]))  # одна строка

    def test_company_olympiad_is_not_partnership(self):
        text = "Отраслевая физико-математическая олимпиада школьников «Росатом» — 100 баллов."
        self.assertEqual(features.find_partners([("", text)]), [])

    def test_next_page_text_without_menu(self):
        html = next_page({
            "burger": {"data": [{"title": "Военный учебный центр", "url": "/vuc"}]},
            "typical": {"data": {"text": "<p>Поступление на <b>военную кафедру</b>: 10.05.01</p>"}},
        })
        text = features.page_text(html)
        self.assertIn("военную кафедру", text)
        self.assertNotIn("Военный учебный центр", text)  # меню на каждой странице — не находка

    def test_side_site_from_menu_is_skipped(self):
        # Меню: «Дополнительное образование» → БАУМАНТЕХ на поддомене — курсы для взрослых, туда не ходим
        menu = next_page({"header": {"data": [{"title": "Дополнительное образование", "children": [
            {"title": "БАУМАНТЕХ", "url": "https://ib.uni.ru/"}]}]}})
        site = {"https://uni.ru/": menu, "https://ib.uni.ru/": "<p>Защита государственной тайны</p>"}
        result = crawler.crawl("uni.ru", lambda url, **kw: site[url].encode() if url in site else (_ for _ in ()).throw(OSError()),
                               respect_robots=False)
        self.assertEqual([p["url"] for p in result["pages"]], ["https://uni.ru/"])

    def test_social_icons_and_russian_network_programs_are_not_findings(self):
        self.assertEqual(features.find_partners([("", "Мы в соцсетях: VK, TG, MAX")]), [])
        self.assertEqual(features.find([("", "Сетевая образовательная программа с РХТУ им. Д.И. Менделеева. "
                                              "Сетевое программирование на C++.")]), [])
        found = features.find([("", "Совместная программа с Университетом Цинхуа (Китай) и обмен студентами.")])
        self.assertEqual([f["feature"] for f in found], ["international"])

    def test_service_words_from_json_are_not_text(self):
        html = next_page({"typical": {"data": {"type": "slider", "color": "#ff9200", "text": "Военный учебный центр"}}})
        self.assertNotIn("slider", features.page_text(html))

    def test_clean_url_and_skipped_hosts(self):
        self.assertEqual(crawler.clean_url("https://uni.ru/a/?utm_source=tg&id=5#top"), "https://uni.ru/a/?id=5")
        self.assertTrue(crawler.SKIP_HOSTS.match("do.bmstu.ru"))
        self.assertFalse(crawler.SKIP_HOSTS.match("priem.bmstu.ru"))


class VuzScanCrawlTests(SimpleTestCase):
    @mock.patch("apps.news.services.fetch", side_effect=fake_fetch)
    def test_crawl_and_collect(self, _):
        with tempfile.TemporaryDirectory() as tmp:
            out = StringIO()
            call_command("vuz_scan", "uni.ru", "--out", tmp, stdout=out)
            [folder] = (Path(tmp) / "uni.ru").iterdir()

            with open(folder / "programs.csv", encoding="utf-8-sig") as f:
                self.assertEqual(len(list(csv.DictReader(f))), 4)
            with open(folder / "partners.csv", encoding="utf-8-sig") as f:
                partners = {r["feature"]: r for r in csv.DictReader(f)}
            self.assertEqual(partners["Яндекс"]["source"], "https://uni.ru/kafedra-yandex")
            with open(folder / "pages.csv", encoding="utf-8-sig") as f:
                pages = {r["url"]: r for r in csv.DictReader(f)}
            self.assertEqual(pages["https://priem.uni.ru/points"]["tables_with_codes"], "1")
            self.assertEqual(pages["https://uni.ru/about"]["saved_as"], "")  # без находок — не сохраняем
            self.assertIn("не прочитан", out.getvalue())  # «PDF» без текста — честно сказали

            # Второй запуск в тот же день — без дублей
            call_command("vuz_scan", "uni.ru", "--out", tmp, stdout=StringIO())
            with open(folder / "partners.csv", encoding="utf-8-sig") as f:
                self.assertEqual(len(list(csv.DictReader(f))), len(partners))


    @mock.patch("apps.news.services.fetch")
    def test_site_that_blocks_bots_is_crawled_as_browser(self, fetch):
        from apps.news.services import FetchError

        def picky(url, as_browser=False, **kwargs):
            if not as_browser:
                raise FetchError("('Connection aborted.', RemoteDisconnected())")
            return fake_fetch(url)

        fetch.side_effect = picky
        with tempfile.TemporaryDirectory() as tmp:
            out = StringIO()
            call_command("vuz_scan", "uni.ru", "--out", tmp, stdout=out)
            self.assertIn("представляюсь браузером", out.getvalue())
            self.assertIn("программ 4", out.getvalue())

    @mock.patch("apps.news.services.fetch")
    def test_failed_run_keeps_previous_results(self, fetch):
        from apps.news.services import FetchError

        with tempfile.TemporaryDirectory() as tmp:
            fetch.side_effect = fake_fetch
            call_command("vuz_scan", "uni.ru", "--out", tmp, stdout=StringIO())
            [folder] = (Path(tmp) / "uni.ru").iterdir()
            self.assertTrue((folder / "programs.csv").exists())
            # Сайт оборвал соединение (МФТИ после большого обхода) — утренний результат цел
            fetch.side_effect = FetchError("SSLError(SSLEOFError(8, 'EOF occurred in violation of protocol'))")
            out = StringIO()
            call_command("vuz_scan", "uni.ru", "--out", tmp, stdout=out)
            self.assertTrue((folder / "programs.csv").exists())
            self.assertIn("Прошлые результаты в папке не тронуты", out.getvalue())
            self.assertIn("оборвал соединение", out.getvalue())
            self.assertNotIn("сертификат", out.getvalue())

    @mock.patch("apps.news.services.fetch")
    def test_errors_are_shown_with_advice(self, fetch):
        from apps.news.services import FetchError

        fetch.side_effect = FetchError("SSLError: [SSL: CERTIFICATE_VERIFY_FAILED] certificate verify failed")
        with tempfile.TemporaryDirectory() as tmp:
            out = StringIO()
            call_command("vuz_scan", "uni.ru", "--out", tmp, stdout=out)
            self.assertIn("CERTIFICATE_VERIFY_FAILED", out.getvalue())
            self.assertIn("сертификату", out.getvalue())


    @mock.patch("apps.news.services.fetch")
    def test_site_closed_by_robots_explains_why(self, fetch):
        fetch.side_effect = lambda url, as_browser=False, **kwargs: (
            b"User-agent: *\nDisallow: /" if url.endswith("robots.txt") else fake_fetch(url)
        )
        with tempfile.TemporaryDirectory() as tmp:
            out = StringIO()
            call_command("vuz_scan", "uni.ru", "--out", tmp, "--respect-robots", stdout=out)
            self.assertIn("robots.txt сайта запрещает", out.getvalue())
            out = StringIO()
            call_command("vuz_scan", "uni.ru", "--out", tmp, stdout=out)  # по умолчанию robots.txt не смотрим
            self.assertIn("программ 4", out.getvalue())


class ScoreTablesTests(SimpleTestCase):
    def test_year_and_meaning_from_two_row_header(self):
        # Как на isot.bmstu.ru: год в первой строке шапки, что в колонке — во второй; кафедры — строками ниже
        rows = [
            ["Направление", "2025", "2025", "2025"],
            ["Направление", "Количество зачисленных", "Мин", "Макс"],
            ["01.03.02", "29", "250", "294"],
            ["кафедра ИУ9", "22", "252", "294"],
        ]
        r = scoretables.interpret(rows, "Баллы поступивших на платную основу обучения")
        self.assertEqual([(c["kind"], c["place_type"], c["year"]) for c in r["columns"]],
                         [("places", "paid", 2025), ("score", "paid", 2025)])  # «Макс» пропущен
        self.assertIn({"direction": "01.03.02", "direction_name": "", "department": "ИУ9", "year": 2025, "place_type": "paid",
                       "kind": "score", "value": 252}, r["records"])

    def test_bmstu_json_table_gets_header_with_years(self):
        [table] = tables.find_tables(POINTS)  # шапка из thead рядом с таблицей
        r = scoretables.interpret(table["rows"], table["title"])
        self.assertEqual({(c["year"], c["kind"], c["place_type"]) for c in r["columns"]},
                         {(y, k, p) for y in (2026, 2025) for k, p in [("score", "budget"), ("avg", "budget"), ("score", "paid")]})
        self.assertIn({"direction": "10.05.01", "direction_name": "Компьютерная безопасность", "department": "ИУ8",
                       "year": 2026, "place_type": "budget",
                       "kind": "score", "value": 290}, r["records"])

    def test_year_from_title_option_or_nowhere(self):
        rows = [["Код", "Проходной балл (бюджет)"], ["09.03.04", "290"]]
        self.assertEqual(scoretables.interpret(rows, "Проходные баллы 2024 года")["records"][0]["year"], 2024)
        self.assertEqual(scoretables.interpret(rows, "", year=2023)["records"][0]["year"], 2023)
        nowhere = scoretables.interpret(rows, "Проходные баллы")
        self.assertEqual(nowhere["records"], [])  # год не придумываем
        self.assertIn("нет года", nowhere["problems"][0])

    def test_price_needs_no_year_and_programs_table_is_not_scores(self):
        prices = scoretables.interpret([["Код", "Цена (стоимость) за год, руб."], ["01.03.02", "699 000"]])
        self.assertEqual(prices["records"][0]["value"], 699000)
        programs = scoretables.interpret([["Код и наименование", "Направленность (профиль)", "Кафедра"],
                                          ["09.03.04 Программная инженерия", "Разработка ПО", "ИУ7"]])
        self.assertFalse(programs["is_scores"])

    def test_last_campaign_year(self):
        self.assertEqual(scoretables.last_campaign_year(date(2026, 10, 13)), 2026)
        self.assertEqual(scoretables.last_campaign_year(date(2026, 3, 1)), 2025)


# Вуз без кафедр и без своих кодов программ (как МФТИ): у направления несколько программ — несколько конкурсов
NO_DEPARTMENTS = next_page({"typical": {"data": {"content": [{}, {"data": {"text": """
<table>
 <tr><td>Код и наименование</td><td>Направленность (профиль)</td><td>Форма обучения</td></tr>
 <tr itemprop="eduOp"><td><span itemprop="eduCode">01.03.02</span> <span itemprop="eduName">ПМИ</span></td>
  <td itemprop="eduProf">Computer Science (ФПМИ)</td><td itemprop="eduForm">очная</td></tr>
 <tr itemprop="eduOp"><td><span itemprop="eduCode">01.03.02</span> <span itemprop="eduName">ПМИ</span></td>
  <td itemprop="eduProf">Прикладная математика и информатика</td><td itemprop="eduForm">очная</td></tr>
</table>"""}}]}}})


class ImportWithoutDepartmentsTests(TestCase):
    def test_each_program_is_its_own_competition(self):
        University.objects.create(name="МФТИ", slug="mipt", city="Долгопрудный", website="https://mipt.ru")
        with tempfile.TemporaryDirectory() as tmp:
            page = Path(tmp) / "education.html"
            page.write_text(NO_DEPARTMENTS, encoding="utf-8")
            call_command("vuz_scan", "mipt.ru", "--file", str(page), "--out", tmp, stdout=StringIO())
            [folder] = (Path(tmp) / "mipt.ru").iterdir()
            for _ in range(2):  # повторный запуск — без дублей
                call_command("import_scan", str(folder), "mipt", stdout=StringIO())
        names = sorted(Program.objects.values_list("name", flat=True))
        self.assertEqual(names, ["Computer Science", "Прикладная математика и информатика"])  # без «(ФПМИ)»
        self.assertEqual(Program.objects.get(name="Computer Science").faculty.name, "ФПМИ")
        self.assertEqual(Track.objects.count(), 2)


class OwnCodeTests(SimpleTestCase):
    def test_spbu_code_in_name(self):
        self.assertEqual(sveden.split_own_code("(СВ.5011.*) Физика"), ("СВ.5011.*", "Физика"))
        self.assertEqual(sveden.split_own_code("Computer Science (ФПМИ)"), ("", "Computer Science (ФПМИ)"))


class ExamsTests(SimpleTestCase):
    def test_list_in_cell_with_choice_and_min_scores(self):
        self.assertEqual(
            exams.parse_cell("Математика (профильная) – 75; Физика / Информатика – 75; Русский язык – 70"),
            [("math", 75, None), ("physics", 75, 1), ("informatics", 75, 1), ("russian", 70, None)],
        )

    def test_direction_name_is_not_an_exam(self):
        rows = [["Код", "Направление", "Вступительные испытания"],
                ["09.03.01", "Информатика и вычислительная техника", "математика 75; физика или информатика 75; русский 70"]]
        [row] = exams.parse_table(rows)
        self.assertEqual([s[0] for s in row["subjects"]], ["math", "physics", "informatics", "russian"])
        # Таблица без колонки испытаний (баллы, цены) — не про предметы
        self.assertEqual(exams.parse_table([["Код", "Проходной балл"], ["09.03.01 Информатика", "290"]]), [])

    def test_column_per_subject(self):
        rows = [["Код", "Математика", "Физика", "Информатика", "Русский язык"], ["01.03.02", "80", "—", "80", "70"]]
        self.assertEqual(exams.parse_table(rows)[0]["subjects"], [("math", 80, None), ("informatics", 80, None), ("russian", 70, None)])

    def test_text_line_without_direction_name(self):
        pages = [("", "Перечень вступительных испытаний\n01.03.02 Прикладная математика и информатика "
                      "математика, информатика, русский язык\n")]
        [row] = exams.parse_text(pages, {"01.03.02": "Прикладная математика и информатика"})
        self.assertEqual([s[0] for s in row["subjects"]], ["math", "informatics", "russian"])


class ImportScanTests(TestCase):
    """vuz_scan → папка → import_scan → база, на маленьком выдуманном вузе."""

    @classmethod
    def setUpTestData(cls):
        cls.uni = University.objects.create(name="Университет", slug="uni", city="Москва", website="https://uni.ru")
        for code, name in [("10.05.01", "Компьютерная безопасность"), ("27.03.05", "Инноватика"),
                           ("10.05.03", "Информационная безопасность АС"), ("13.03.02", "Электроэнергетика")]:
            Direction.objects.create(code=code, name=name)
        cls.ib = Program.objects.create(university=cls.uni, direction=Direction.objects.get(code="10.05.01"),
                                        department="ИУ8 - Информационная безопасность")
        cls.innov = Program.objects.create(university=cls.uni, direction=Direction.objects.get(code="27.03.05"),
                                           department="ИБМ")
        PassingScore.objects.create(program=cls.ib, year=2025, place_type="budget", score=270,
                                    source_url="https://vuzopedia.ru", checked_at="2026-10-01")
        for order, (code, name) in enumerate([("russian", "Русский язык"), ("math", "Математика"),
                                              ("physics", "Физика"), ("informatics", "Информатика")]):
            Subject.objects.create(code=code, name=name, order=order)

    def scan(self, tmp):
        site = {
            **SITE,
            "https://uni.ru/kafedra-yandex": "<p>Базовая кафедра Яндекса: 10.05.01. Направление 10.05.01: допуск "
                                             "к сведениям, составляющим государственную тайну.</p>",
            "https://uni.ru/about": "<p>В университете есть военный учебный центр.</p>",  # про вуз, без кодов
            "https://uni.ru/abitur/": "<table><tr><td>Код</td><td>Направление</td><td>Вступительные испытания</td></tr>"
                                      "<tr><td>10.05.01</td><td>Компьютерная безопасность</td>"
                                      "<td>Математика – 70; Физика / Информатика – 65; Русский язык – 60</td></tr></table>",
        }

        def fetch(url, **kwargs):
            if url not in site:
                raise OSError("404")
            return site[url].encode()

        with mock.patch("apps.news.services.fetch", side_effect=fetch):
            call_command("vuz_scan", "uni.ru", "--out", tmp, stdout=StringIO())
        [folder] = (Path(tmp) / "uni.ru").iterdir()
        return folder

    def test_folder_to_database(self):
        with tempfile.TemporaryDirectory() as tmp:
            folder = self.scan(tmp)
            out = StringIO()
            call_command("import_scan", str(folder), "uni", stdout=out)

            # Баллы с таблицы страницы: год из шапки, старое значение заменено и показано в отчёте
            score = self.ib.scores.get(year=2025, place_type="budget")
            self.assertEqual((score.score, score.avg_score), (275, Decimal("282.10")))
            self.assertIn("было 270, стало 275", out.getvalue())
            # Программы обучения: ИБМ3 → конкурс факультета ИБМ; адаптационный план — к ИУ8
            self.assertEqual(Track.objects.get(code="27.03.05-10").program, self.innov)
            self.assertTrue(Track.objects.get(code="10.05.01/62").is_adapted)
            # Особенности: с кодом — у конкурса, без кода — у вуза; всё «На проверке»
            self.assertEqual(ProgramFeature.objects.get(program=self.ib, feature__code="secrecy").status, "pending")
            self.assertTrue(UniversityFeature.objects.filter(university=self.uni, feature__code="military").exists())
            # Предметы — со страницы «Абитуриентам»: физика или информатика — один на выбор
            subjects = {ps.subject.code: (ps.min_score, ps.choice_group) for ps in self.ib.subjects.all()}
            self.assertEqual(subjects, {"math": (70, None), "physics": (65, 1), "informatics": (65, 1), "russian": (60, None)})
            # Партнёр — на проверку, «базовая кафедра» — не компания
            partnership = Partnership.objects.get(university=self.uni, partner__name="Яндекс")
            self.assertEqual(partnership.status, "pending")
            self.assertFalse(Partner.objects.filter(name="базовая кафедра").exists())

            # Решение человека повторная загрузка не трогает, дублей нет
            UniversityFeature.objects.filter(university=self.uni).update(status="rejected")
            counts = (PassingScore.objects.count(), Track.objects.count(), ProgramFeature.objects.count())
            call_command("import_scan", str(folder), "uni", stdout=StringIO())
            self.assertEqual((PassingScore.objects.count(), Track.objects.count(), ProgramFeature.objects.count()), counts)
            self.assertFalse(UniversityFeature.objects.filter(university=self.uni, status="pending").exists())

    def test_dry_run_creates_nothing_and_no_create_only_updates(self):
        with tempfile.TemporaryDirectory() as tmp:
            folder = self.scan(tmp)
            call_command("import_scan", str(folder), "uni", "--dry-run", stdout=StringIO())
            self.assertEqual(self.ib.scores.get(year=2025).score, 270)  # ничего не сохранено
            self.assertFalse(Program.objects.filter(direction__code="10.05.03").exists())
            call_command("import_scan", str(folder), "uni", "--no-create", stdout=StringIO())
            self.assertFalse(Program.objects.filter(direction__code="10.05.03").exists())
            self.assertEqual(self.ib.scores.get(year=2025, place_type="budget").score, 275)  # существующие — обновлены

    def test_creates_missing_competitions_and_directions(self):
        Program.objects.all().delete()  # как в новой базе Docker: вуз есть, конкурсов нет
        Direction.objects.filter(code="10.05.03").delete()
        with tempfile.TemporaryDirectory() as tmp:
            folder = self.scan(tmp)
            call_command("import_scan", str(folder), "uni", stdout=StringIO())
        ib3 = Program.objects.get(direction__code="10.05.03")  # «10.05.03 ИУ8» со страницы баллов
        self.assertEqual(ib3.department, "ИУ8")
        self.assertEqual(ib3.scores.get(year=2026, place_type="paid").score, 229)
        self.assertEqual(Direction.objects.get(code="10.05.03").name,
                         "Информационная безопасность автоматизированных систем")  # название — с сайта вуза
        # У ФН7 нет данных за свежий 2026 год — исторический конкурс не создаётся
        self.assertFalse(Program.objects.filter(direction__code="13.03.02").exists())
        # Программы из /sveden/ сели в конкурсы со страницы баллов, а не создали свои
        self.assertEqual(Track.objects.get(code="10.05.01-02").program.department, "ИУ8")
        self.assertEqual(Program.objects.filter(direction__code="10.05.01").count(), 1)


# Текст PDF СПбГУ «Информация о результатах приема … в 2025 году» (pypdf, как есть; строки сокращены)
RESULTS_HEADER = """Информация о результатах приема на обучение в СПбГУ по образовательным программам бакалавриата и программам специалитета в {year} году
Минимальная сумма 
набранных баллов по 
всем вступительным 
испытаниям (только 
баллы ЕГЭ и 
дополнительных ВИ)
Минимальная сумма набранных 
баллов по всем вступительным 
испытаниям (с учетом 
индивидуальных достижений)
Средняя сумма 
набранных баллов 
ЕГЭ и 
дополнительных ВИ
Минимальная сумма 
набранных баллов по 
всем вступительным 
испытаниям (только 
баллы ЕГЭ и 
дополнительных ВИ)
Минимальная сумма набранных 
баллов по всем вступительным 
испытаниям (с учетом 
индивидуальных достижений)
Средняя сумма 
набранных баллов  
ЕГЭ и 
дополнительных ВИ
Количество 
зачисленных
Количество 
поданных 
заявлений
Количество 
зачисленных
Количество 
поданных 
заявлений
"""
RESULTS_2025 = RESULTS_HEADER.format(year=2025) + """01.03.01 Математика
Математика (с дополнительной квалификацией 
«Специалист по научно-исследовательским 
разработкам»)
Очная 269 279 276,33 243 253 255,50 55 1215 4 214
01.03.02 Прикладная математика и информатика Современное программирование (с 
дополнительной квалификацией «Программист») Очная 283 293 286,53 250 259 259,00 40 3309 8 974
02.03.01 Математика и компьютерные науки AI360: Математика машинного обучения Очная 287 297 293,50 — — — 30 1975 0 355
02.03.01 Математика и компьютерные науки Науки о данных очная —* —* —* 256 256 261,60 30 576
* — в 2025 году все бюджетные места заняты зачисленными без вступительных испытаний, в пределах особой квоты
Обучение за счет средств федерального бюджета … Обучение по договорам об образовании
"""
RESULTS_2024 = RESULTS_HEADER.format(year=2024) + """01.03.01 Математика Математика очная 281 285 285,25 244 245 257,13 55 667 8 102
01.03.01 Математика Математика и механика (закрыта) очная 250 255 260,00 — — — 10 100 0 5
Обучение за счет средств федерального бюджета … Обучение по договорам об образовании
"""
ADMISSION_2025 = """Информация о результатах приема за 2025 год
Код, шифр Наименование … Уровень образования: 1) высшее образование – бакалавриат; 2) … Средняя сумма набранных баллов
01.03.01 Математика 1 1 58 0 0 4 95,16
40.03.01 Юриспруденция 1 2 0 0 0 28 59,46
01.04.01 Математика 3 1 20 0 0 1 90,00
"""
EXAM_LIST = """ПЕРЕЧЕНЬ ВСТУПИТЕЛЬНЫХ ИСПЫТАНИЙ, ЗНАЧЕНИЯ МИНИМАЛЬНЫХ БАЛЛОВ, ПРИОРИТЕТНОСТЬ ВСТУПИТЕЛЬНЫХ ИСПЫТАНИЙ
Уровень Наименование направления Наименование программы Форма обучения Приоритетность ВИ Предметы
бакалавриат
01.03.02 Прикладная 
математика и информатика
Современное программирование (с 
дополнительной квалификацией «Программист»)
очная 40
1 Математика русский 70 100 письменная*
2 Информатика русский 60 100 письменная*
3 Русский язык русский 60 100 письменная*
бакалавриат 38.03.01 Экономика Экономика очная 6
1 Математика русский 27 100 письменная*
2 (предмет по 
выбору 
поступающего)
Обществознание русский 42 100 письменная*
История русский 32 100 письменная*
3 Русский язык русский 36 100 письменная*
"""


class PdfResultsTests(SimpleTestCase):
    def test_scores_by_program_with_year_budget_and_paid(self):
        table = pdfresults.results_table([("стр. 1", RESULTS_2025)])
        self.assertEqual(table["year"], 2025)
        self.assertEqual([(c["kind"], c["place_type"]) for c in table["columns"][:6]],
                         [("score_exams", "budget"), ("score", "budget"), ("avg", "budget"),
                          ("score_exams", "paid"), ("score", "paid"), ("avg", "paid")])
        first, second, ai, data = table["rows"]
        self.assertTrue(first["text"].endswith("«Специалист по научно-исследовательским разработкам»)"))
        self.assertIn("научно-исследовательским", first["text"])  # перенос после дефиса склеен без пробела
        self.assertEqual(first["values"][("score", "budget")], 279)  # проходной — с индивидуальными достижениями
        self.assertEqual(first["values"][("avg", "paid")], Decimal("255.50"))
        self.assertEqual(second["form"], "очная")
        self.assertIsNone(ai["values"][("score", "paid")])  # «—»: на платное не зачисляли
        # «Количество поданных заявлений» — объединённая ячейка, в строке её нет; «—*» по сноске — льготники
        self.assertEqual(data["values"][("score", "paid")], 256)
        self.assertEqual(data["marks"][("score", "budget")], "benefit")

    def test_program_name_is_separated_from_direction(self):
        names = {"Фундаментальные математика и механика"}
        self.assertEqual(pdfresults.split_program("Фундаментальная математика и механика Фундаментальная механика", names),
                         "Фундаментальная механика")  # окончания в старых таблицах другие
        self.assertEqual(pdfresults.split_program("Математика Математика", {"Математика"}), "Математика")
        self.assertEqual(pdfresults.split_program("Неизвестно что", {"Математика"}), "")

    def test_admission_results_pdf_has_year(self):
        table = pdfresults.admission_table([("стр. 1", ADMISSION_2025)])
        self.assertEqual(table["year"], 2025)
        self.assertEqual([(r["direction"], r["form"], r["federal"], r["avg_budget"]) for r in table["rows"]],
                         [("01.03.01", "очная", "58", "95.16"), ("40.03.01", "очно-заочная", "0", "59.46")])

    def test_admission_results_pdf_with_form_rows(self):
        text = ("федеральное государственное автономное образовательное учреждение\n"
                "Информация о результатах приема по каждой профессии … с указанием средней суммы набранных баллов\n"
                "№ Код Наименование Уровень Форма Результаты приема Средняя сумма\n"
                "1 01.03.01 Математика \nБазовое \nвысшее \nобразование \nОчная 15 0 0 2 289.60 \n"
                "Очно-заочная - - - - - \n"
                "8 19.03.01 Биотехнология Базовое \nвысшее Очная 72 0 0 9 291.40 \n"
                "1 01.04.01 Математика \nСпециализированное \nвысшее образование - \nмагистратура \nОчная 5 0 0 1 35.00 \n")
        table = pdfresults.admission_table([("стр. 1", text)])
        self.assertIsNone(table["year"])  # года нет — его поставит import_scan по дате сбора
        self.assertEqual([(r["direction"], r["direction_name"], r["federal"], r["avg"]) for r in table["rows"]],
                         [("01.03.01", "Математика", "15", "289.60"), ("19.03.01", "Биотехнология", "72", "291.40")])

    def test_not_results(self):
        self.assertIsNone(pdfresults.results_table([("", "Правила приёма\n01.03.01 Математика")]))
        self.assertIsNone(pdfresults.admission_table([("", RESULTS_2025)]))

    def test_exam_list_by_program(self):
        rows = exams.parse_list([("", EXAM_LIST)])
        self.assertEqual([r["direction"] for r in rows], ["01.03.02", "38.03.01"])
        self.assertIn("Современное программирование", rows[0]["text"])
        self.assertEqual(rows[0]["subjects"], [("math", 70, None), ("informatics", 60, None), ("russian", 60, None)])
        self.assertEqual(rows[1]["subjects"], [("math", 27, None), ("social", 42, 1), ("history", 32, 1), ("russian", 36, None)])
        # Приём в филиал — не наши испытания
        self.assertEqual(exams.parse_list([("", "ПРИЕМ В ФИЛИАЛ … В ТАШКЕНТЕ\n" + EXAM_LIST)]), [])

    def test_score_table_rows_are_not_exams(self):
        names = {"03.03.02": "Физика", "45.03.01": "Филология", "01.03.02": "Прикладная математика и информатика"}
        pages = [("", "вступительным испытаниям\n03.03.02 Физика Физика очная 247 250 259,06 — — — 50 524 0 11\n"
                      "45.03.01 Филология Английский язык и литература\n"
                      "01.03.02 Прикладная математика и информатика Прикладная математика, программирование и\n")]
        self.assertEqual(exams.parse_text(pages, names), [])

    def test_fresh_bachelor_documents_first(self):
        docs = [("https://u.ru/priem_bac_spec_2017.pdf", "Информация о результатах приема"),
                ("https://u.ru/priem_mag_2026.pdf", "Информация о результатах приема магистратуры"),
                ("https://u.ru/priem_bac_spec_2025.pdf", "Информация о результатах приема"),
                ("https://u.ru/bak_spec_prog_VI_2026.pdf", "Перечень программ и вступительные испытания")]
        ranked = sorted(docs, key=lambda d: -crawler.doc_priority(*d))
        self.assertEqual([u.rsplit("/", 1)[1] for u, _ in ranked],
                         ["bak_spec_prog_VI_2026.pdf", "priem_bac_spec_2025.pdf", "priem_bac_spec_2017.pdf", "priem_mag_2026.pdf"])


class ImportPdfResultsTests(TestCase):
    """СПбГУ: конкурс — программа; баллы только в PDF; в /sveden/ и старые программы, где набора уже нет."""

    def test_spbu_like_folder(self):
        uni = University.objects.create(name="СПбГУ", slug="spbu", city="Санкт-Петербург", website="https://spbu.ru")
        for code, name in [("01.03.01", "Математика"), ("01.03.02", "Прикладная математика и информатика"),
                           ("02.03.01", "Математика и компьютерные науки"), ("40.03.01", "Юриспруденция")]:
            Direction.objects.create(code=code, name=name)
        for order, code in enumerate(["russian", "math", "informatics", "social", "history"]):
            Subject.objects.create(code=code, name=code, order=order)
        # Конкурс из прошлого запуска по старой программе из /sveden/ — набора на неё нет
        Program.objects.create(university=uni, direction=Direction.objects.get(code="01.03.01"), name="Математика")
        texts = {"doc1.pdf": RESULTS_2025, "doc2.pdf": RESULTS_2024, "doc3.pdf": ADMISSION_2025, "doc4.pdf": EXAM_LIST}
        with tempfile.TemporaryDirectory() as tmp:
            folder = Path(tmp) / "2026-10-17"
            folder.mkdir()
            sources = {}
            for name in texts:
                (folder / name).write_bytes(b"%PDF-1.4")
                sources[name] = f"https://abiturient.spbu.ru/{name}"
            (folder / "sources.json").write_text(json.dumps(sources), encoding="utf-8")
            with open(folder / "programs.csv", "w", encoding="utf-8", newline="") as f:
                writer = csv.writer(f)
                writer.writerow(["section", "direction", "direction_name", "code", "name", "department", "form", "duration", "plan_url"])
                writer.writerow(["", "01.03.01", "Математика", "CB.5000.*", "Математика", "", "очная", "", ""])
                writer.writerow(["", "01.03.02", "Прикладная математика и информатика", "CB.5300.*",
                                 "Современное программирование (с дополнительной квалификацией «Программист»)", "", "очная", "", ""])
            with mock.patch("apps.sources.features.document_pages", side_effect=lambda content, name: [("стр. 1", texts[name])]):
                out = StringIO()
                call_command("import_scan", str(folder), "spbu", stdout=out)

        programs = Program.objects.filter(university=uni)
        self.assertEqual(programs.count(), 4)  # конкурсы — программы приёма 2025; старая «Математика» удалена
        self.assertFalse(programs.filter(name="Математика").exists())
        math = programs.get(name__startswith="Математика (с дополнительной")
        self.assertEqual(math.scores.get(year=2025, place_type="budget").score, 279)
        self.assertEqual(math.scores.get(year=2025, place_type="paid").avg_score, Decimal("255.50"))
        # 2024: «Математика» — та же программа до того, как к названию дописали квалификацию
        self.assertEqual(math.scores.get(year=2024, place_type="budget").score, 285)
        self.assertEqual(programs.get(name="Науки о данных").scores.get(year=2025, place_type="budget").mark, "benefit")
        # Программа из /sveden/ села в свой конкурс
        prog = programs.get(direction__code="01.03.02")
        self.assertEqual(prog.tracks.get().code, "CB.5300.*")
        # Предметы — по программе из перечня испытаний
        self.assertEqual({ps.subject.code: ps.min_score for ps in prog.subjects.all()},
                         {"math": 70, "informatics": 60, "russian": 60})
        # Результаты приёма — с годом из заголовка PDF
        from apps.scores.models import AdmissionResult
        self.assertEqual(AdmissionResult.objects.get(university=uni, direction__code="01.03.01").year, 2025)
        self.assertIn("Удалено конкурсов, которых нет в приёме 2025", out.getvalue())


class GroupsTests(SimpleTestCase):
    """МФТИ: конкурс — конкурсная группа; направление — строка-раздел, школа — колонка или раздел."""

    STATISTICS = [
        ["Результаты приёма на бюджет"] * 6,
        ["Физтех-школа", "Конкурсная группа", "Вид конкурса", "Подано заявлений",
         "Средний балл по 300-балльной шкале с учетом ИД", "Проходной балл с учетом ИД"],
        ["01.03.02 Прикладная математика и информатика"] * 6,
        ["ФПМИ", "Прикладная математика и информатика", "Основные места", "2462", "310", "310"],
        ["ФПМИ", "Прикладная математика и информатика", "Особая квота", "120", "283,9", "262"],
        ["Результаты приёма на контракт"] * 6,
        ["Физтех-школа", "Конкурсная группа", "Вид конкурса", "Подано заявлений",
         "Средний балл по 300-балльной шкале с учетом ИД", "Проходной балл с учетом ИД"],
        ["01.03.02 Прикладная математика и информатика"] * 6,
        ["ФПМИ", "Прикладная математика и информатика", "Основные места", "837", "292", "269"],
    ]
    EXAMS = [
        ["Физтех-школа прикладной математики и информатики (ФПМИ)"] * 3,
        ["Образовательные программы", "Конкурсная группа", "Вступительные испытания (по приоритету)"],
        ["Направление 01.03.02 Прикладная математика и информатика"] * 3,
        ["Программы, реализуемые на русском языке"] * 3,
        ["AI360: Передовые методы искусственного интеллекта", "Прикладная математика и информатика",
         "Математика, информатика, русский язык"],
        ["Computer Science/Информатика", "Computer Science for foreign citizens (для иностранных граждан)",
         "Математика, информатика"],
    ]

    def test_statistics_year_from_address_budget_and_contract(self):
        table = groups.parse(self.STATISTICS, "", "https://pk.mipt.ru/bachelor/statistics/2026_statistics/stat2026.htm")
        self.assertEqual(table["year"], 2026)
        self.assertEqual([r["values"] for r in table["rows"]], [  # квоты пропущены, проходной — по общему конкурсу
            {("avg", "budget"): 310.0, ("score", "budget"): 310},
            {("avg", "paid"): 292.0, ("score", "paid"): 269},
        ])
        self.assertEqual(table["rows"][0]["faculty"], "ФПМИ")

    def test_programs_inside_groups_and_exams(self):
        table = groups.parse(self.EXAMS, "", "https://pk.mipt.ru/bachelor/exams_2026/")
        first, foreign = table["rows"]
        self.assertEqual((first["faculty"], first["faculty_name"]),
                         ("ФПМИ", "Физтех-школа прикладной математики и информатики"))
        self.assertEqual((first["program"], first["group"]),
                         ("AI360: Передовые методы искусственного интеллекта", "Прикладная математика и информатика"))
        self.assertEqual(foreign["group"], "Computer Science for foreign citizens")  # без «(для иностранных граждан)»
        self.assertEqual(exams.parse_cell("Математика, физика/информатика, русский язык"),
                         [("math", None, None), ("physics", None, 1), ("informatics", None, 1), ("russian", None, None)])

    def test_not_a_group_table(self):
        self.assertIsNone(groups.parse([["Код", "Проходной балл"], ["01.03.02", "290"]]))


class ExamMatrixTests(SimpleTestCase):
    def test_bmstu_minimum_scores_with_priorities(self):
        text = ("Значения минимально необходимых баллов ЕГЭ\n"
                "Наименование направления подготовки\n(специальности) – НП(С)\nКод\nНП(С)\n"
                "Минимально необходимые баллы по 100-балльной шкале\nРусск.\nязык\nМате-\nматика Физика\n"
                "Инфо-\nрматика\nи ИКТ\nОбще-\nство-\nзнание\nАнглийс\nкий язык\n"
                "Прикладная математика и информатика 01.03.02 46\n(III)\n46\n(II)\n46\n(I)\n46\n(I) - -\n"
                "Экономика 38.03.01 46\n(III)\n46\n(I) - - 46\n(II) 46\n(II)\n"
                "Механика 01.04.03 46\n(III)\n46\n(II)\n46\n(I) - - -\n")
        rows = exams.parse_matrix([("", text)])
        self.assertEqual(rows, [
            {"direction": "01.03.02", "department": "", "subjects": [
                ("russian", 46, None), ("math", 46, None), ("physics", 46, 1), ("informatics", 46, 1)]},
            {"direction": "38.03.01", "department": "", "subjects": [
                ("russian", 46, None), ("math", 46, None), ("social", 46, 1), ("foreign", 46, 1)]},
        ])


class HseTablesTests(SimpleTestCase):
    """ВШЭ: конкурс — образовательная программа; направление — строка-раздел; испытания строкой на предмет."""

    def test_scores_by_program(self):
        rows = [
            ["Направление подготовки (специальность) / образовательная программа",
             "Проходной балл на бюджетные места", "Проходной балл на платные места"],
            ["01.00.00 Математика и механика"] * 3,
            ["НАПРАВЛЕНИЕ ПОДГОТОВКИ 01.03.02 ПРИКЛАДНАЯ МАТЕМАТИКА И ИНФОРМАТИКА"] * 3,
            ["Прикладная математика и информатика", "-*", "260"],
            ["Прикладной анализ данных (полностью платная программа)", "-", "220"],
        ]
        table = groups.parse(rows, "НИУ ВШЭ (г. Москва)", "https://ba.hse.ru/result2025")
        self.assertEqual(table["year"], 2025)
        self.assertEqual([(r["direction"], r["group"], r["values"]) for r in table["rows"]], [
            ("01.03.02", "Прикладная математика и информатика", {("score", "paid"): 260}),
            ("01.03.02", "Прикладной анализ данных", {("score", "paid"): 220}),
        ])

    def test_exams_one_row_per_subject(self):
        from apps.sources.management.commands.import_scan import group_subjects

        rows = [
            ["№ п/п", "Образовательная программа бакалавриата", "Состав вступительных испытаний",
             "Приоритетность", "Минимальные баллы"],
            ["ОЧНАЯ ФОРМА ОБУЧЕНИЯ"] * 5,
            ["Направление подготовки 01.03.01 Математика"] * 5,
            ["1", "Математика", "математика", "1", "75"],
            ["1", "Математика", "физика/информатика", "2", "70"],
            ["1", "Математика", "русский язык", "3", "65"],
        ]
        table = groups.parse(rows, "Бакалавриат:", "https://ba.hse.ru/minkrit")
        self.assertEqual({r["form"] for r in table["rows"]}, {"очная"})
        self.assertEqual(group_subjects([(r["exams"], r["min_score"]) for r in table["rows"]]), [
            ("math", 75, None), ("physics", 70, 1), ("informatics", 70, 1), ("russian", 65, None)])


class JsonScoresTests(SimpleTestCase):
    """ИТМО: баллы по направлениям за годы — в JSON страницы abit.itmo.ru/bachelor."""

    def test_records_by_year_with_exams(self):
        from . import jsonscores

        scores = [
            {"title": "01.03.02 «Прикладная математика и информатика»", "year": 2023, "degree": "bachelor",
             "study_form": "internal", "pass_score": 294, "average_score": 97.7, "disciplines": []},
            {"title": "Прикладная математика и информатика", "direction_codes": ["01.03.02"], "year": 2026,
             "degree": "bachelor", "study_form": "internal", "pass_score": None, "disciplines": [
                 {"priority": 1, "min_score": 0, "type": "common", "discipline": {"title": "Математика"}},
                 {"priority": 2, "min_score": 0, "type": "common", "discipline": {"title": "Информатика"}},
                 {"priority": 2, "min_score": 0, "type": "common", "discipline": {"title": "Физика"}},
                 {"priority": 3, "min_score": 0, "type": "common", "discipline": {"title": "Русский язык"}},
                 {"priority": 1, "min_score": 0, "type": "spo", "discipline": {"title": "Информационные технологии"}},
             ]},
        ]
        html = next_page({"x": {"scores": scores}}).replace('"initialState"', '"pageProps"')
        old, new = jsonscores.tables(html)
        self.assertEqual((old["year"], old["rows"][0]["group"], old["rows"][0]["values"]),
                         (2023, "Прикладная математика и информатика", {("score", "budget"): 294}))
        self.assertEqual(new["rows"][0]["subjects"],
                         [("math", None, None), ("informatics", None, 1), ("physics", None, 1), ("russian", None, None)])


class RenderTests(SimpleTestCase):
    def test_empty_shell_needs_browser(self):
        from . import render

        shell = b'<html><body><main class="container"></main><script>kit.start(app)</script></body></html>'
        self.assertTrue(render.needs_browser(shell))
        self.assertFalse(render.needs_browser(b"<html><body><table>" + "<tr><td>Мехмат</td><td>324</td></tr>".encode() * 30
                                              + b"</table><script>x()</script></body></html>"))
        self.assertFalse(render.needs_browser(b"%PDF-1.4 ..."))


class NameTablesTests(SimpleTestCase):
    """МГУ: баллы без кодов направлений, код — из таблицы стоимости или справочника."""

    def test_scores_and_codes(self):
        from . import nametables

        scores = [["Факультет", "Специальность, направление подготовки", "Проходной балл"],
                  ["Механико-математический факультет", "МАТЕМАТИКА", "322/400"],
                  ["Исторический факультет", "ИСТОРИЯ (ГРУППА ОБРАЗОВАТЕЛЬНЫХ ПРОГРАММ)", "351/400"],
                  ["Филиал МГУ в г. Севастополе", "ЭКОНОМИКА", "261/400"]]
        prices = [["Уровень подготовки", "Направление/специальность", "Форма обучения", "Название", "Стоимость"],
                  ["специалитет", '"Фундаментальные математика и механика" (01.05.01)', "очная", "МАТЕМАТИКА", "428 040 руб."],
                  ["бакалавриат", '"Математика" (01.03.01)', "очно-заочная", "МАТЕМАТИКА", "271 800 руб."]]
        table = nametables.score_table(scores, "Проходные баллы в 2025 году на бюджетные места")
        self.assertEqual(table["year"], 2025)
        self.assertEqual([r["name"] for r in table["rows"]], ["Математика", "История (группа образовательных программ)"])
        index = nametables.code_index([("Механико-математический факультет", prices)])
        directions = {"46.03.01": "История", "01.03.01": "Математика"}
        self.assertEqual(nametables.find_code("Механико-математический факультет", "Математика", index, directions), "01.05.01")
        self.assertEqual(nametables.find_code("Исторический факультет", "История (группа образовательных программ)",
                                              index, directions), "46.03.01")


class KcpTablesTests(SimpleTestCase):
    """МГУ: перечень испытаний (kcp_bak.pdf) и минимальные баллы (minimum.pdf)."""

    def test_exam_blocks(self):
        from . import kcptables

        text = ("математика (ДВИ, письменно) (1) математика (ЕГЭ) (2) физика (ЕГЭ) или информатика (ЕГЭ) "
                "(один по выбору поступающего) (3) русский язык (ЕГЭ) (4) обществознание (ЕГЭ) (2) русский язык (ЕГЭ) (3)")
        blocks = kcptables.split_blocks(text)
        self.assertEqual(len(blocks), 2)
        self.assertEqual(kcptables.parse_exam_block(blocks[0]), [
            ("dvi", None, "math", "ДВИ"), ("math", None, "math", "ЕГЭ"), ("physics", 1, "physics", "ЕГЭ"),
            ("informatics", 1, "informatics", "ЕГЭ"), ("russian", None, "russian", "ЕГЭ")])
        self.assertEqual([s[0] for s in kcptables.parse_exam_block(blocks[1])], ["social", "russian"])
        self.assertIsNone(kcptables.parse_exam_block([("математика (ЕГЭ)", 1), ("слово", 2)]))

    def test_minimum_scores(self):
        from . import kcptables

        text = ("1.3. Для поступающих на механико-математический факультет следующее минимальное количество баллов "
                "в форме ЕГЭ:\nдля поступающих на обучение по специальности «Фундаментальная математика и механика»:\n"
                "математика – 70 баллов;\nфизика – 55 баллов;\n"
                "1.4. Для поступающих на механико-математический факультет на обучение по специальности "
                "«Фундаментальная математика и механика» минимальное количество баллов дополнительного вступительного "
                "испытания по математике, – 50 баллов.\n"
                "1.6. Для поступающих на филологический факультет по направлению «Лингвистика» ЕГЭ по математике, – 60 баллов.\n")
        rules = kcptables.parse_minimum(text)
        self.assertEqual(kcptables.minimum_for(rules, "Механико-математический факультет", "Фундаментальные математика и механика"),
                         ({"math": 70, "physics": 55}, 50))
        self.assertEqual(kcptables.minimum_for(rules, "Химический факультет", "Фундаментальная и прикладная химия"), ({}, None))
        self.assertEqual(kcptables.minimum_for(rules, "Исторический факультет", "Лингвистика"), ({}, None))
        self.assertEqual(kcptables.row_names('Специальность "Физика" (образовательная программа "Теория") (очная форма)'),
                         ("Физика", ["Теория"]))


class MephiTablesTests(SimpleTestCase):
    def test_year_from_tab_and_subject_rows(self):
        html = ('<div id="2024"><p>Проходные баллы по направлениям</p><table><tr><th>Код</th><th>Проходной балл</th></tr>'
                '<tr><td>01.03.02</td><td>305</td></tr></table></div>')
        [table] = tables.find_tables(html.encode())
        self.assertIn("2024", table["title"])
        rows = [["ОСП", "Код", "Направление", "Вступительное испытание (общеобразовательное)",
                 "Минимальный балл (бюджет)", "Минимальный балл (платники)"],
                ["НИЯУ МИФИ (г.Москва)", "01.03.02", "ПМИ", "Математика", "75", "70"],
                ["НИЯУ МИФИ (г.Москва)", "01.03.02", "ПМИ", "Физика/Информатика", "75/70", "70/70"],
                ["НИЯУ МИФИ (г.Москва)", "01.03.02", "ПМИ", "Русский язык", "70", "65"],
                ["ОТИ", "09.03.01", "ИВТ", "Математика", "40", "40"]]
        self.assertEqual(exams.parse_subject_rows(rows, "Москва"), [{"direction": "01.03.02", "department": "", "subjects": [
            ("math", 75, None), ("physics", 75, 1), ("informatics", 70, 1), ("russian", 70, None)]}])
