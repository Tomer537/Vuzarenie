"""Тест и остальной сайт (план адаптивного теста, 7; 12.1, № 17–20)."""
from unittest import mock

from django.test import Client, TestCase
from django.urls import reverse

from apps.accounts.models import User
from apps.catalog.models import Direction, Program, University
from apps.recs.interests import apply_quiz, take_quiz
from apps.recs.models import UserInterest
from apps.recs.store import INTERESTS_SESSION_KEY, UserStore

from .. import config, services
from ..bank import load_bank
from ..models import InterestArea, QuizResult
from ..testing import make_quiz_result

# Персонаж сквозного теста: строгий порядок типов и областей — что выше, то и выбирает
TYPE_ORDER = ["artistic", "social", "enterprising", "conventional", "realistic", "investigative"]
AREA_ORDER = ["design", "media", "philology"]


class EndToEndTests(TestCase):
    """Гость честно проходит тест через страницы (без JS) — «Мои интересы» и чипы подбора ровно top_areas."""

    fixtures = ["quiz", "quiz_items"]
    SEEDS = (1, 2, 3, 4, 5)

    @classmethod
    def setUpTestData(cls):
        # По программе в каждой из 16 областей: чип подбора есть только у области с программами
        university = University.objects.create(name="Тестовый", slug="tu", city="Москва")
        for area in InterestArea.objects.all():
            group = area.group_list()[0]
            code = f"{group}.03.01" if len(group) == 2 else group
            direction, _ = Direction.objects.get_or_create(code=code, defaults={"name": area.name})
            Program.objects.create(university=university, direction=direction, name=area.name)

    def prefer(self, item):
        area_rank = AREA_ORDER.index(item.area_code) if item.area_code in AREA_ORDER else len(AREA_ORDER)
        return (TYPE_ORDER.index(item.type_code), area_rank)

    def pass_quiz(self):
        bank = load_bank()
        for _ in range(40):
            question = self.client.get(reverse("quiz")).context["question"]
            pair = question["pair"]
            # Сервер меряет время от показа вопроса; в тесте ответ мгновенный — «показываем» на 3 с раньше
            session = self.client.session
            run = session[services.RUN_KEY]
            run["shown_at"] -= 3
            session[services.RUN_KEY] = run
            session.save()
            choice = "a" if self.prefer(bank.items[pair.a]) <= self.prefer(bank.items[pair.b]) else "b"
            response = self.client.post(reverse("quiz_answer"), {"choice": choice, "step": question["step"]})
            if response["Location"] == reverse("quiz_result"):
                return services.QuizResult(**self.client.session[services.RESULT_KEY])
        self.fail("Тест не закончился")

    def test_17_clear_result_marks_only_top_areas(self):
        for seed in self.SEEDS:
            with self.subTest(seed=seed), mock.patch("apps.quiz.services.secrets.randbelow", return_value=seed):
                self.client = Client()  # новый гость
                result = self.pass_quiz()
                self.assertEqual(result.seed, seed)
                self.assertNotEqual(result.confidence, "unclear")
                self.assertEqual(result.top_types[0], "artistic")
                self.assertTrue(2 <= len(result.top_areas) <= config.TOP_AREAS_MAX)
                self.assertEqual(self.client.session[INTERESTS_SESSION_KEY],
                                 {code: {"state": "on", "source": "quiz"} for code in result.top_areas})
                self.assertEqual(sorted(self.client.get(reverse("podbor")).context["selected_areas"]),
                                 sorted(result.top_areas))
                page = self.client.get(reverse("quiz_result"))
                self.assertEqual([a.code for a in page.context["areas"]], result.top_areas)


class QuizInterestsTests(TestCase):
    fixtures = ["quiz"]

    def setUp(self):
        self.user = User.objects.create_user(email="u@a.ru", password="pass12345!")
        self.store = UserStore(self.user)

    def records(self):
        return dict(UserInterest.objects.filter(user=self.user).values_list("area__code", "source"))

    def test_17_only_top_areas_not_all_areas_of_type(self):
        # Исследователь: у типа 4 области, а тест выбрал две
        result = make_quiz_result(self.user, ["investigative"], ["chemistry", "biology"])
        take_quiz(self.store, result)
        self.assertEqual(self.records(), {"chemistry": "quiz", "biology": "quiz"})

    def test_18_unclear_no_quiz_records_manual_kept_by_backfill(self):
        self.store.set("law", "on", "manual")
        self.store.set("physics", "on", "quiz")
        apply_quiz(self.store, make_quiz_result(self.user, [], [], confidence="unclear"))
        self.assertEqual(self.records(), {"law": "manual"})  # старая on / quiz удалена, ручная осталась

    def test_18_unclear_quiz_page_marks_nothing(self):
        # Страница теста заменяет интересы целиком (план системы рекомендаций, 3.3) — чипов нет
        self.store.set("physics", "on", "quiz")
        take_quiz(self.store, make_quiz_result(self.user, [], [], confidence="unclear"))
        self.assertEqual(self.records(), {})


class OldResultTests(TestCase):
    """Только результат старого теста (версия 1) — тест считается непройденным (7.3)."""

    fixtures = ["quiz"]

    def setUp(self):
        self.user = User.objects.create_user(email="old@a.ru", password="pass12345!")
        QuizResult.objects.create(user=self.user, version=1, scores={"artistic": 100, "realistic": 100})
        self.client.force_login(self.user)

    def test_19_pages_open_and_quiz_not_taken(self):
        for name in ("home", "feed", "podbor", "profile", "quiz_result"):
            with self.subTest(page=name):
                self.assertEqual(self.client.get(reverse(name)).status_code, 200)
        self.assertFalse(self.client.get(reverse("home")).context["has_quiz"])
        self.assertFalse(self.client.get(reverse("podbor")).context["has_quiz"])
        self.assertFalse(self.client.get(reverse("feed")).context["personalized"])
        profile = self.client.get(reverse("profile"))
        self.assertIsNone(profile.context["result"])
        self.assertContains(profile, "Тест обновился — пройдите заново")
        self.assertContains(self.client.get(reverse("quiz_result")), "Тест обновился")

    def test_19_new_result_wins_over_old(self):
        make_quiz_result(self.user, ["social"], ["psychology", "history"])
        self.assertTrue(self.client.get(reverse("home")).context["has_quiz"])
        self.assertNotContains(self.client.get(reverse("profile")), "Тест обновился")


class NextStepTests(TestCase):
    """Кнопка результата теста ведёт к следующему шагу пути: баллы, если их нет, иначе подбор."""

    fixtures = ["quiz", "subjects"]

    def result_page(self, with_exams):
        from apps.podbor.services import save_user_exams

        user = User.objects.create_user(email="n@a.ru", password="pass12345!")
        make_quiz_result(user, ["realistic"], ["it"])
        if with_exams:
            save_user_exams(user, {"math": 80})
        self.client.force_login(user)
        return self.client.get(reverse("quiz_result"))

    def test_without_exams_leads_to_exams(self):
        response = self.result_page(with_exams=False)
        self.assertEqual(response.context["next_step"]["key"], "exams")
        self.assertContains(response, f'<a href="{reverse("exams")}" class="btn btn--primary btn--lg">Дальше: ввести баллы</a>')

    def test_with_exams_leads_to_podbor(self):
        response = self.result_page(with_exams=True)
        self.assertEqual(response.context["next_step"]["key"], "podbor")
        self.assertContains(response, f'<a href="{reverse("podbor")}" class="btn btn--primary btn--lg">Подобрать программы</a>')


class HomeTests(TestCase):
    fixtures = ["quiz"]

    def test_20_questions_count_from_config(self):
        response = self.client.get(reverse("home"))
        self.assertEqual(response.context["questions_count"], config.TYPICAL_LENGTH)
        self.assertContains(response, f'примерно из <span class="num">{config.TYPICAL_LENGTH}</span> вопросов')
