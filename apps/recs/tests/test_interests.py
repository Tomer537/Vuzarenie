"""Интересы: тест, форма подбора (без HTTP). Номера сценариев — из плана, 12.1."""
from django.test import TestCase

from apps.accounts.models import User
from apps.recs.interests import (
    apply_quiz, differs_from_quiz, quiz_areas, reset_to_quiz, save_selected, strong_types, take_quiz,
)
from apps.recs.store import UserStore

ON_QUIZ = {"state": "on", "source": "quiz"}
ON_MANUAL = {"state": "on", "source": "manual"}
OFF_MANUAL = {"state": "off", "source": "manual"}

# Творец заметно выше остальных (пример preview@navigator.local из плана, 4.1)
ARTIST = {"artistic": 88, "realistic": 62, "social": 62, "conventional": 62, "enterprising": 62, "investigative": 50}
# Пять типов в пределах 15 — тест ничего не различает
FLAT = {"realistic": 80, "investigative": 78, "artistic": 75, "social": 72, "enterprising": 70, "conventional": 40}
# Результат Глеба: Практик 100, Творец 88 — оба сильные при пороге 15
GLEB = {"realistic": 100, "artistic": 88, "conventional": 75, "enterprising": 75, "social": 50, "investigative": 50}
# Исследователь выше остальных
SCIENTIST = {"investigative": 90, "realistic": 50, "artistic": 50, "social": 50, "enterprising": 50, "conventional": 50}

ALL_AREAS = [
    "it", "math", "physics", "chemistry", "biology", "medicine", "engineering", "architecture",
    "economics", "management", "law", "media", "philology", "history", "psychology", "design",
]


class StrongTypesTests(TestCase):
    def test_one_type_stands_out(self):
        self.assertEqual(strong_types(ARTIST), ["artistic"])

    def test_gap_15_keeps_second_type(self):
        self.assertEqual(strong_types(GLEB), ["realistic", "artistic"])  # 88 ≥ 100 − 15

    def test_more_than_three_strong_means_none(self):
        self.assertEqual(strong_types(FLAT), [])

    def test_no_quiz(self):
        self.assertEqual(strong_types(None), [])


class InterestsTestCase(TestCase):
    fixtures = ["quiz"]

    def setUp(self):
        self.user = User.objects.create_user(email="u@example.com", password="pass12345")
        self.store = UserStore(self.user)


class QuizAreasTests(InterestsTestCase):
    def test_areas_by_main_type(self):
        self.assertEqual([a.code for a in quiz_areas(ARTIST)], ["design", "media", "philology"])

    def test_stronger_type_first(self):
        # Сначала Практик, потом Творец; внутри типа — по названию (Архитектура, Машиностроение, Программирование)
        self.assertEqual(
            [a.code for a in quiz_areas(GLEB)],
            ["architecture", "engineering", "it", "design", "media", "philology"],
        )


class TakeQuizTests(InterestsTestCase):
    """Тест заменяет интересы, а не добавляется поверх (план, 3.3)."""

    def test_1_one_strong_type(self):
        take_quiz(self.store, ARTIST)
        self.assertEqual(self.store.get_all(), {"design": ON_QUIZ, "media": ON_QUIZ, "philology": ON_QUIZ})

    def test_2_no_strong_types_no_chips(self):
        self.store.set("physics", "on", "manual")
        take_quiz(self.store, FLAT)
        self.assertEqual(self.store.get_all(), {})  # чипов нет — интересы не учитываются

    def test_replaces_manual_on_and_off(self):
        take_quiz(self.store, ARTIST)
        save_selected(self.store, ["media", "philology", "physics"], ALL_AREAS)  # дизайн off, физика on
        self.assertEqual(self.store.get_all()["design"], OFF_MANUAL)
        take_quiz(self.store, ARTIST)  # повторный тест
        self.assertEqual(self.store.get_all(), {"design": ON_QUIZ, "media": ON_QUIZ, "philology": ON_QUIZ})

    def test_retake_removes_previous_quiz_areas(self):
        take_quiz(self.store, ARTIST)
        take_quiz(self.store, SCIENTIST)
        self.assertEqual(set(self.store.get_all()), {"physics", "chemistry", "biology", "medicine"})

    def test_turns_off_all_areas_keeps_city(self):
        self.store.set_prefs(city="Томск", place="budget")
        save_selected(self.store, [], ALL_AREAS)
        take_quiz(self.store, ARTIST)
        prefs = self.store.get_prefs()
        self.assertEqual((prefs["all_areas"], prefs["city"], prefs["place"]), (False, "Томск", "budget"))


class SharedReplaceTests(InterestsTestCase):
    def test_take_quiz_and_reset_use_one_replace(self):
        from unittest import mock

        with mock.patch("apps.recs.interests.replace_with_quiz") as replace:
            take_quiz(self.store, ARTIST)
            reset_to_quiz(self.store, ARTIST)
        self.assertEqual(replace.call_count, 2)


class ApplyQuizBackfillTests(InterestsTestCase):
    """apply_quiz — только для recs_backfill: тест поверх записей, ручные не трогает."""

    def test_keeps_manual(self):
        self.store.set("physics", "on", "manual")
        apply_quiz(self.store, ARTIST)
        self.assertEqual(self.store.get_all(), {
            "physics": ON_MANUAL, "design": ON_QUIZ, "media": ON_QUIZ, "philology": ON_QUIZ,
        })


class SaveSelectedTests(InterestsTestCase):
    """Все шесть строк таблицы из плана, 3.3, на одном нажатии «Показать программы»."""

    def test_table(self):
        self.store.set("media", "on", "quiz")       # on / quiz, отмечен → без изменений
        self.store.set("design", "on", "quiz")      # on / quiz, снят → off / manual
        self.store.set("law", "on", "manual")       # on / manual, снят → удалить
        self.store.set("history", "off", "manual")  # off / manual, отмечен → on / manual
        self.store.set("biology", "off", "manual")  # off / manual, снят → без изменений
        # physics: нет записи, отмечен → on / manual; it: нет записи, снят → ничего

        save_selected(self.store, ["media", "history", "physics"], ALL_AREAS)
        self.assertEqual(self.store.get_all(), {
            "media": ON_QUIZ,
            "design": OFF_MANUAL,
            "history": ON_MANUAL,
            "biology": OFF_MANUAL,
            "physics": ON_MANUAL,
        })

    def test_no_chips_deletes_everything_and_turns_on_all_areas(self):
        self.store.set("design", "on", "quiz")
        self.store.set("physics", "on", "manual")
        self.store.set("law", "off", "manual")
        save_selected(self.store, [], ALL_AREAS)
        # Удалены все записи, и исключение тоже: снятый чип не показывает «исключено»
        self.assertEqual(self.store.get_all(), {})
        self.assertTrue(self.store.get_prefs()["all_areas"])

    def test_any_chip_turns_off_all_areas(self):
        save_selected(self.store, [], ALL_AREAS)
        save_selected(self.store, ["physics"], ALL_AREAS)
        self.assertFalse(self.store.get_prefs()["all_areas"])
        self.assertEqual(self.store.get_all(), {"physics": ON_MANUAL})

    def test_5_unchecked_manual_area_is_removed(self):
        save_selected(self.store, ["physics"], ALL_AREAS)
        save_selected(self.store, [], ALL_AREAS)
        self.assertEqual(self.store.get_all(), {})

    def test_hidden_chips_untouched(self):
        # Области без программ нет среди чипов: человек не мог её снять
        self.store.set("design", "on", "quiz")
        save_selected(self.store, ["physics"], ["physics", "media"])
        self.assertEqual(self.store.get_all(), {"design": ON_QUIZ, "physics": ON_MANUAL})


class ResetToQuizTests(InterestsTestCase):
    def test_back_to_quiz(self):
        apply_quiz(self.store, ARTIST)
        save_selected(self.store, ["media", "physics"], ALL_AREAS)  # дизайн и филология off, физика on
        self.store.set_prefs(city="Томск", place="paid", max_fee=100000)
        self.assertTrue(differs_from_quiz(self.store, ARTIST))

        reset_to_quiz(self.store, ARTIST)
        self.assertEqual(self.store.get_all(), {"design": ON_QUIZ, "media": ON_QUIZ, "philology": ON_QUIZ})
        self.assertEqual(self.store.get_prefs(), {"city": "", "place": "any", "max_fee": None, "all_areas": False})
        self.assertFalse(differs_from_quiz(self.store, ARTIST))

    def test_reset_turns_off_all_areas(self):
        apply_quiz(self.store, ARTIST)
        save_selected(self.store, [], ALL_AREAS)
        self.assertTrue(differs_from_quiz(self.store, ARTIST))  # режим включён — есть что сбросить
        reset_to_quiz(self.store, ARTIST)
        self.assertFalse(self.store.get_prefs()["all_areas"])
        self.assertEqual(set(self.store.get_all()), {"design", "media", "philology"})

    def test_cleared_quiz_areas_differ_from_quiz(self):
        apply_quiz(self.store, ARTIST)
        save_selected(self.store, [], ALL_AREAS)  # сняла все чипы
        self.assertTrue(differs_from_quiz(self.store, ARTIST))  # есть что сбросить

    def test_without_quiz_everything_neutral(self):
        save_selected(self.store, ["physics"], ALL_AREAS)
        reset_to_quiz(self.store, None)
        self.assertEqual(self.store.get_all(), {})
