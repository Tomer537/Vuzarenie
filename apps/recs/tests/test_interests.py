"""Интересы: тест, форма подбора (без HTTP). Номера сценариев — из плана, 12.1."""
from django.test import TestCase

from apps.accounts.models import User
from apps.quiz.models import QuizResult
from apps.quiz.testing import quiz_result_data
from apps.recs.interests import (
    apply_quiz, differs_from_quiz, quiz_areas, reset_to_quiz, save_selected, strong_types, take_quiz,
)
from apps.recs.store import UserStore

ON_QUIZ = {"state": "on", "source": "quiz"}
ON_MANUAL = {"state": "on", "source": "manual"}
OFF_MANUAL = {"state": "off", "source": "manual"}



def result(top_types=(), top_areas=(), confidence="clear"):
    """Результат теста (версия 2) без базы. Сильные типы и области решает сам тест (план адаптивного теста, 6.1)."""
    return QuizResult(**quiz_result_data(list(top_types), list(top_areas), confidence))


# Творец — явный тип, подходящие области — все три его
ARTIST = result(["artistic"], ["design", "media", "philology"])
# Тест ничего не различает — явного типа нет
FLAT = result(confidence="unclear")
# Практик и Творец — оба сильные; подходящих областей не больше четырёх, лучшая первой
GLEB = result(["realistic", "artistic"], ["it", "engineering", "design", "media"])
# Исследователь
SCIENTIST = result(["investigative"], ["physics", "chemistry", "biology", "medicine"])

ALL_AREAS = [
    "it", "math", "physics", "chemistry", "biology", "medicine", "engineering", "architecture",
    "economics", "management", "law", "media", "philology", "history", "psychology", "design",
]


class StrongTypesTests(TestCase):
    def test_one_type_stands_out(self):
        self.assertEqual(strong_types(ARTIST), ["artistic"])

    def test_order_from_result(self):
        """Порог сильного типа решает тест (TYPE_GAP в apps/quiz/config.py, проверка — test_engine)."""
        self.assertEqual(strong_types(GLEB), ["realistic", "artistic"])

    def test_unclear_means_none(self):
        self.assertEqual(strong_types(FLAT), [])

    def test_no_quiz(self):
        self.assertEqual(strong_types(None), [])


class InterestsTestCase(TestCase):
    fixtures = ["quiz"]

    def setUp(self):
        self.user = User.objects.create_user(email="u@example.com", password="pass12345")
        self.store = UserStore(self.user)


class QuizAreasTests(InterestsTestCase):
    def test_areas_from_top_areas(self):
        self.assertEqual([a.code for a in quiz_areas(ARTIST)], ["design", "media", "philology"])
        self.assertEqual(quiz_areas(FLAT), [])
        self.assertEqual(quiz_areas(None), [])

    def test_best_area_first(self):
        # Порядок — как в результате теста (лучшая первой), а не по типам и названиям
        self.assertEqual([a.code for a in quiz_areas(GLEB)], ["it", "engineering", "design", "media"])


class TakeQuizTests(InterestsTestCase):
    """Тест заменяет только свои отметки, ручной выбор остаётся (план, 3.3; с 05.10.2026)."""

    def test_1_one_strong_type(self):
        take_quiz(self.store, ARTIST)
        self.assertEqual(self.store.get_all(), {"design": ON_QUIZ, "media": ON_QUIZ, "philology": ON_QUIZ})

    def test_2_no_strong_types_removes_only_quiz(self):
        take_quiz(self.store, ARTIST)
        self.store.set("physics", "on", "manual")
        take_quiz(self.store, FLAT)
        self.assertEqual(self.store.get_all(), {"physics": ON_MANUAL})  # отметки теста ушли, ручная осталась

    def test_manual_on_survives_retake_off_in_result_turns_on(self):
        take_quiz(self.store, ARTIST)
        save_selected(self.store, ["media", "philology", "physics"], ALL_AREAS)  # дизайн off, физика on
        self.assertEqual(self.store.get_all()["design"], OFF_MANUAL)
        take_quiz(self.store, ARTIST)  # повторный тест: дизайн снова в результате
        self.assertEqual(self.store.get_all(), {
            "design": ON_QUIZ,  # «не моё» у области из нового результата — включается
            "media": ON_QUIZ, "philology": ON_QUIZ,
            "physics": ON_MANUAL,  # ручная осталась
        })

    def test_manual_off_outside_result_stays_off(self):
        self.store.set("law", "off", "manual")
        take_quiz(self.store, ARTIST)
        self.assertEqual(self.store.get_all()["law"], OFF_MANUAL)

    def test_quiz_area_not_written_over_manual_on(self):
        self.store.set("design", "on", "manual")
        take_quiz(self.store, ARTIST)
        self.assertEqual(self.store.get_all()["design"], ON_MANUAL)

    def test_manual_survive_retake_for_guest(self):
        from django.contrib.sessions.backends.db import SessionStore as DjangoSession

        from apps.recs.store import SessionStore

        guest = SessionStore(DjangoSession())
        take_quiz(guest, ARTIST)
        save_selected(guest, ["media", "philology", "physics"], ALL_AREAS)  # дизайн off, физика on
        take_quiz(guest, SCIENTIST)
        self.assertEqual(guest.get_all(), {
            "design": OFF_MANUAL,  # не в новом результате — «не моё» остаётся
            "physics": ON_MANUAL,  # ручная on в результате — как есть
            "chemistry": ON_QUIZ, "biology": ON_QUIZ, "medicine": ON_QUIZ,
        })
        take_quiz(guest, ARTIST)
        self.assertEqual(guest.get_all()["design"], ON_QUIZ)  # снова в результате — включается

    def test_retake_removes_previous_quiz_areas(self):
        take_quiz(self.store, ARTIST)
        take_quiz(self.store, SCIENTIST)
        self.assertEqual(self.store.get_all(), dict.fromkeys(["physics", "chemistry", "biology", "medicine"], ON_QUIZ))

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

    def test_reset_removes_manual_too(self):
        take_quiz(self.store, ARTIST)
        save_selected(self.store, ["media", "philology", "physics"], ALL_AREAS)  # дизайн off, физика on
        reset_to_quiz(self.store, ARTIST)
        self.assertEqual(self.store.get_all(), {"design": ON_QUIZ, "media": ON_QUIZ, "philology": ON_QUIZ})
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
