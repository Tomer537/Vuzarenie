from datetime import date
from types import SimpleNamespace

from django.core.cache import cache
from django.test import SimpleTestCase, TestCase
from django.urls import reverse

from apps.catalog.models import Direction, Program, University
from apps.scores.models import PassingScore
from apps.scores.services import FULL, LATEST_YEAR_DEFAULT, LATEST_YEAR_KEY, latest_year, score_chart


def row(year, place_type, score, places=None):
    return SimpleNamespace(year=year, place_type=place_type, score=score, places=places,
                           source_url="https://example.com", checked_at=date(2026, 9, 30))


class ScoreChartTests(SimpleTestCase):
    def test_budget_values_for_labels_on_chart(self):
        chart = score_chart([row(2023, "budget", 295), row(2024, "budget", 301), row(2025, "budget", 298),
                             row(2024, "paid", 260)])
        values = chart["budget_values"]
        self.assertEqual([(v["year"], v["score"]) for v in values], [(2023, 295), (2024, 301), (2025, 298)])
        # Координаты те же, что у линии: числа встают ровно на её точки
        points = [tuple(map(float, p.split(","))) for p in chart["budget_points"].split()]
        self.assertEqual([(v["x"], v["y"]) for v in values], points)
        self.assertEqual(chart["last_x"], values[-1]["x"])  # у платного пунктира чисел нет — в списке только бюджет

    def test_no_values_without_chart(self):
        self.assertEqual(score_chart([row(2025, "budget", 298)])["budget_values"], [])  # один год — графика нет
        self.assertEqual(score_chart([])["budget_values"], [])
        # Бюджетных точек меньше двух — подписывать нечего, даже если у платного есть линия
        chart = score_chart([row(2024, "budget", 300), row(2024, "paid", 250), row(2025, "paid", 255)])
        self.assertTrue(chart["has_chart"])
        self.assertEqual(chart["budget_values"], [])

    def test_many_years(self):
        chart = score_chart([row(2018 + i, "budget", 250 + 7 * i) for i in range(8)])
        self.assertEqual([v["year"] for v in chart["budget_values"]], list(range(2018, 2026)))


class ChartScaleTests(SimpleTestCase):
    def y_range(self, chart):
        ys = [v["y"] for v in chart["budget_values"]]
        return max(ys) - min(ys)

    def test_close_values_do_not_look_like_growth(self):
        flat = score_chart([row(2023, "budget", 253), row(2024, "budget", 254), row(2025, "budget", 255)])
        steep = score_chart([row(2023, "budget", 200), row(2024, "budget", 240), row(2025, "budget", 280)])
        full = FULL["bottom"] - FULL["top"]
        self.assertLess(self.y_range(flat), 0.2 * full)  # +2 из 255 — около 7% высоты, не вся
        self.assertAlmostEqual(self.y_range(steep), full, places=0)  # заметный рост по-прежнему во всю высоту

    def test_scale_centred_on_data(self):
        chart = score_chart([row(2023, "budget", 250), row(2024, "budget", 252), row(2025, "budget", 250)])
        middle = (FULL["top"] + FULL["bottom"]) / 2
        ys = [v["y"] for v in chart["budget_values"]]
        self.assertAlmostEqual((max(ys) + min(ys)) / 2, middle, delta=0.1)

    def test_equal_scores_in_the_middle(self):
        chart = score_chart([row(2024, "budget", 300), row(2025, "budget", 300)])
        self.assertEqual({v["y"] for v in chart["budget_values"]}, {(FULL["top"] + FULL["bottom"]) / 2})

    def test_history_for_two_years(self):
        chart = score_chart([row(2024, "budget", 253), row(2025, "budget", 255), row(2025, "paid", 190)])
        self.assertEqual(chart["year_count"], 2)
        self.assertEqual(chart["history"], [
            {"label": "бюджет", "values": [{"year": 2024, "score": 253}, {"year": 2025, "score": 255}]},
            {"label": "платное", "values": [{"year": 2025, "score": 190}]},
        ])


class LatestYearTests(TestCase):
    """Год проходных в подвале: последний в базе, кэш на час, без данных — 2025 (docs/redesign-v5/PROMPT.md, 6.1, ответ 3)."""

    def setUp(self):
        cache.delete(LATEST_YEAR_KEY)
        self.addCleanup(cache.delete, LATEST_YEAR_KEY)

    def test_default_without_scores(self):
        self.assertEqual(latest_year(), LATEST_YEAR_DEFAULT)

    def test_latest_year_and_cache(self):
        university = University.objects.create(name="У", slug="u", city="Москва")
        direction = Direction.objects.create(code="01.03.01", name="Математика")
        program = Program.objects.create(university=university, direction=direction, name="Математика")
        for year in (2023, 2024):
            PassingScore.objects.create(program=program, year=year, place_type="budget", score=250,
                                        source_url="https://example.com", checked_at=date(2026, 9, 1))
        self.assertEqual(latest_year(), 2024)
        PassingScore.objects.create(program=program, year=2025, place_type="budget", score=250,
                                    source_url="https://example.com", checked_at=date(2026, 9, 1))
        with self.assertNumQueries(0):
            self.assertEqual(latest_year(), 2024)  # до истечения часа — из кэша
        cache.delete(LATEST_YEAR_KEY)
        self.assertEqual(latest_year(), 2025)

    def test_footer_shows_year(self):
        response = self.client.get(reverse("about"))
        self.assertContains(response, f"Проходные баллы с сайтов вузов, приём {LATEST_YEAR_DEFAULT}")
