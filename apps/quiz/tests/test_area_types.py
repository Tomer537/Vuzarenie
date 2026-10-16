"""Главные типы областей (docs/redesign-v5/PROMPT.md, раздел 8): «Программирование и IT» — Исследователь,
главный тип каждой области входит в её типы. Данные — в трёх местах: data/interest_areas.csv, фикстура quiz.json
и база (data-миграция 0009)."""
import csv
import importlib
import json
from pathlib import Path

from django.apps import apps as global_apps
from django.test import TestCase
from django.urls import reverse

from apps.catalog.models import Direction, Program, University
from apps.quiz.models import InterestArea, InterestType
from apps.quiz.testing import make_quiz_result

ROOT = Path(__file__).resolve().parents[3]
migration = importlib.import_module("apps.quiz.migrations.0009_it_main_type_investigative")


class MainTypeRuleTests(TestCase):
    fixtures = ["quiz"]

    def test_main_type_is_one_of_area_types_in_fixture(self):
        areas = InterestArea.objects.select_related("main_type").prefetch_related("interest_types")
        self.assertEqual(areas.count(), 16)
        for area in areas:
            with self.subTest(area=area.code):
                self.assertIsNotNone(area.main_type)
                self.assertIn(area.main_type, area.interest_types.all())
        self.assertEqual(InterestArea.objects.get(code="it").main_type.code, "investigative")

    def test_csv_matches_fixture_and_rule(self):
        fixture = json.loads((ROOT / "apps/quiz/fixtures/quiz.json").read_text())
        type_names = {o["pk"]: o["fields"]["name"] for o in fixture if o["model"] == "quiz.interesttype"}
        main_by_code = {o["fields"]["code"]: type_names[o["fields"]["main_type"]]
                        for o in fixture if o["model"] == "quiz.interestarea"}
        with open(ROOT / "data/interest_areas.csv", encoding="utf-8") as f:
            rows = list(csv.DictReader(f))
        self.assertEqual(len(rows), 16)
        for row in rows:
            with self.subTest(area=row["code"]):
                types = [t.strip() for t in row["interest_types"].split(",")]
                self.assertIn(row["main_type"], types)  # главный тип входит в типы области
                self.assertEqual(row["main_type"], main_by_code[row["code"]])  # CSV и фикстура совпадают
        self.assertEqual(next(r for r in rows if r["code"] == "it")["main_type"], "Исследователь")


class ItMainTypeMigrationTests(TestCase):
    """Data-миграция 0009: Практик → Исследователь у IT и обратно; чужие правки из админки не трогает."""

    fixtures = ["quiz"]

    def it_type(self):
        return InterestArea.objects.get(code="it").main_type.code

    def set_it(self, code):
        InterestArea.objects.filter(code="it").update(main_type=InterestType.objects.get(code=code))

    def test_forward_and_backward(self):
        self.set_it("realistic")  # как в базе до миграции
        migration.forward(global_apps, None)
        self.assertEqual(self.it_type(), "investigative")
        migration.backward(global_apps, None)
        self.assertEqual(self.it_type(), "realistic")
        migration.forward(global_apps, None)  # повторный прогон ничего не ломает
        migration.forward(global_apps, None)
        self.assertEqual(self.it_type(), "investigative")

    def test_keeps_manual_choice(self):
        self.set_it("conventional")  # тип поменяли в админке на другой
        migration.forward(global_apps, None)
        self.assertEqual(self.it_type(), "conventional")
        migration.backward(global_apps, None)
        self.assertEqual(self.it_type(), "conventional")

    def test_other_areas_untouched(self):
        before = dict(InterestArea.objects.exclude(code="it").values_list("code", "main_type__code"))
        self.set_it("realistic")
        migration.forward(global_apps, None)
        migration.backward(global_apps, None)
        self.assertEqual(dict(InterestArea.objects.exclude(code="it").values_list("code", "main_type__code")), before)

    def test_empty_database_is_noop(self):
        InterestArea.objects.all().delete()
        InterestType.objects.all().delete()
        migration.forward(global_apps, None)
        migration.backward(global_apps, None)


class ItColorTests(TestCase):
    """После смены типа IT показывается цветом Исследователя: главная, результат теста, подбор, профиль, гайд."""

    fixtures = ["quiz", "subjects"]

    @classmethod
    def setUpTestData(cls):
        from apps.scores.services import latest_year
        latest_year()
        uni = University.objects.create(name="А университет", slug="a", city="Москва")
        cs = Direction.objects.create(code="09.03.01", name="Информатика и вычислительная техника")
        cls.program = Program.objects.create(university=uni, direction=cs, name="Информатика")

    def test_home_cloud(self):
        html = self.client.get(reverse("home")).content.decode()
        self.assertIn('<label class="fill c--investigative"><input type="checkbox" class="visually-hidden" name="areas" '
                      'value="it" data-type="investigative"', html)

    def test_podbor_and_profile_lines(self):
        from apps.accounts.models import User
        from apps.podbor.models import SavedProgram
        user = User.objects.create_user(email="u@example.com", password="pass12345!")
        SavedProgram.objects.create(user=user, program=self.program)
        self.client.force_login(user)
        line = '<span class="a fill is-on c--investigative">Программирование</span>'
        self.assertIn(line, self.client.get(reverse("podbor") + "?all=1").content.decode())
        self.assertIn(line, self.client.get(reverse("profile")).content.decode())

    def test_quiz_result_area(self):
        from apps.accounts.models import User
        user = User.objects.create_user(email="u@example.com", password="pass12345!")
        make_quiz_result(user, ["investigative"], ["it"])
        self.client.force_login(user)
        html = self.client.get(reverse("quiz_result")).content.decode()
        self.assertIn('<span class="fill is-on c--investigative">Программирование и IT</span>', html)

    def test_guide_counts_it_under_investigative(self):
        tiles = {t["code"]: t for t in self.client.get(reverse("guide")).context["type_tiles"]}
        self.assertEqual([a["code"] for a in tiles["investigative"]["areas"]], ["it"])
        self.assertEqual(tiles["investigative"]["programs_count"], 1)
        self.assertNotIn("realistic", tiles)  # у Практика в этой базе программ больше нет
