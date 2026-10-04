"""Фигуры текущей пары на странице теста (план дизайна теста v2, 4 и 8.1, тесты из 8.4)."""
from unittest import mock

from django.test import TestCase
from django.urls import reverse

from .. import figures
from ..models import QuizItem


class PairFiguresTests(TestCase):
    fixtures = ["quiz", "quiz_items"]

    def setUp(self):
        items = QuizItem.objects.select_related("interest_type", "area__main_type")
        self.area_item = items.filter(area__isnull=False).first()
        self.type_item = items.filter(area__isnull=True).first()

    def test_both_items_get_two_different_figures(self):
        figs = figures.pair_figures(self.area_item, self.type_item, 7)
        for side in ("a", "b"):
            self.assertEqual(len(figs[side]), 2)
            self.assertNotEqual(figs[side][0]["name"], figs[side][1]["name"])
            for f in figs[side]:
                self.assertTrue(f["svg"].lstrip().startswith("<svg"))

    def test_figure_types_match_item_types(self):
        figs = figures.pair_figures(self.area_item, self.type_item, 3)
        self.assertEqual({f["type_code"] for f in figs["a"]}, {self.area_item.type_code})
        self.assertEqual({f["type_code"] for f in figs["b"]}, {self.type_item.type_code})

    def test_area_item_uses_its_area(self):
        for number in range(1, 13):
            figs = figures.pair_figures(self.area_item, self.type_item, number)
            self.assertEqual({f["area_code"] for f in figs["a"]}, {self.area_item.area.code})

    def test_item_without_area_uses_an_area_of_its_type(self):
        type_areas = set(self.type_item.interest_type.main_areas.values_list("code", flat=True))
        seen = set()
        for number in range(1, 31):
            figs = figures.pair_figures(self.area_item, self.type_item, number)
            areas = {f["area_code"] for f in figs["b"]}
            self.assertEqual(len(areas), 1)  # обе фигуры — из одной области
            self.assertLessEqual(areas, type_areas)
            seen |= areas
        self.assertGreater(len(seen), 1)  # область меняется от вопроса к вопросу

    def test_same_question_same_figures_next_question_other(self):
        def names(number):
            figs = figures.pair_figures(self.area_item, self.type_item, number)
            return [f["name"] for f in figs["a"] + figs["b"]]

        self.assertEqual(names(5), names(5))
        self.assertGreater(len({tuple(names(n)) for n in range(1, 11)}), 1)

    def test_same_area_pair_gives_four_different_figures(self):
        item_a, item_b = QuizItem.objects.filter(area=self.area_item.area)[:2]
        for number in range(1, 31):
            figs = figures.pair_figures(item_a, item_b, number)
            names = {(f["area_code"], f["name"]) for f in figs["a"] + figs["b"]}
            self.assertEqual(len(names), 4, number)

    def test_layout_is_question_number_mod_6(self):
        for number in (1, 6, 7, 12, 31):
            self.assertEqual(figures.pair_figures(self.area_item, self.type_item, number)["layout"], number % 6)

    def test_no_figure_files_gives_empty_lists(self):
        with mock.patch.object(figures, "area_figures", return_value=[]):
            figs = figures.pair_figures(self.area_item, self.type_item, 1)
        self.assertEqual((figs["a"], figs["b"]), ([], []))


class QuestionFiguresTests(TestCase):
    fixtures = ["quiz", "quiz_items"]

    def test_quiz_page_question_has_pair_figures(self):
        question = self.client.get(reverse("quiz")).context["question"]
        items = QuizItem.objects.in_bulk([question["pair"].a, question["pair"].b])
        figs = question["figures"]
        self.assertEqual(figs["layout"], question["number"] % 6)
        self.assertEqual({f["type_code"] for f in figs["a"]}, {items[question["pair"].a].type_code})
        self.assertEqual({f["type_code"] for f in figs["b"]}, {items[question["pair"].b].type_code})

    def test_reload_shows_same_figures(self):
        first = self.client.get(reverse("quiz")).context["question"]["figures"]
        again = self.client.get(reverse("quiz")).context["question"]["figures"]
        self.assertEqual(first, again)
