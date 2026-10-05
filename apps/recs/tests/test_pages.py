"""Лента «Вузы» и главная на профиле (этап 5). Номера сценариев — из плана, 12.1."""
import re

from django.urls import reverse

from apps.accounts.models import Favorite, User
from apps.catalog.models import Direction, University
from apps.podbor.models import SavedProgram
from apps.recs.store import UserStore

from .test_scoring import SAFE, ScoringTestCase


class PagesTestCase(ScoringTestCase):
    def login(self, interests=None):
        user = User.objects.create_user(email="u@example.com", password="pass12345!")
        for code, (state, source) in (interests or {}).items():
            UserStore(user).set(code, state, source)
        self.client.force_login(user)
        return user

    def slugs(self, universities):
        return [u.slug for u in universities]


class FeedTests(PagesTestCase):
    def test_guest_without_signals(self):
        self.program(self.a, self.phys, "Физика")
        self.program(self.b, self.econ, "Экономика", SAFE)
        response = self.client.get(reverse("feed"))
        # Без сигналов: больше программ с проходными — выше; витрина — единственная с проходными
        self.assertEqual(self.slugs(response.context["universities"]), ["b", "a"])
        self.assertEqual(response.context["featured"]["program"].name, "Экономика")
        self.assertContains(response, "После теста покажем выше")
        self.assertNotContains(response, "Подобрано по вашим интересам и баллам")

    def test_15_order_by_university_score(self):
        small = University.objects.create(name="Я маленький", slug="small", city="Томск")
        for n in range(3):
            self.program(small, self.phys, f"Физика {n}")
        self.program(self.b, self.phys, "Физика Б")
        for n in range(5):
            self.program(self.b, self.econ, f"Экономика {n}")
        self.login({"physics": ("on", "manual")})
        response = self.client.get(reverse("feed"))
        self.assertEqual(self.slugs(response.context["universities"])[:2], ["small", "b"])
        self.assertContains(response, "Подобрано по вашим интересам и баллам.")
        self.assertFalse(response.context["personalized"])  # теста нет — полос «Ваш результат» нет

    def test_featured_university_first(self):
        # Лучший вуз по счёту — А (две отмеченные физики), но проходные есть только у программы Б
        self.program(self.a, self.phys, "Физика А1")
        self.program(self.a, self.phys, "Физика А2")
        self.program(self.b, self.phys, "Физика Б", SAFE)
        self.login({"physics": ("on", "manual")})
        response = self.client.get(reverse("feed"))
        self.assertEqual(response.context["featured"]["program"].name, "Физика Б")
        self.assertEqual(self.slugs(response.context["universities"]), ["b", "a"])

    def test_featured_never_without_passing(self):
        self.program(self.a, self.phys, "Физика")
        self.login({"physics": ("on", "manual")})
        self.assertIsNone(self.client.get(reverse("feed")).context["featured"])

    def test_13_excluded_area_present_at_bottom(self):
        design_uni = University.objects.create(name="В дизайна", slug="design", city="Москва")
        self.program(design_uni, self.design, "Дизайн", SAFE)
        self.program(self.a, self.phys, "Физика")
        self.program(self.b, self.econ, "Экономика")
        self.login({"design": ("off", "manual"), "physics": ("on", "manual")})
        context = self.client.get(reverse("feed")).context
        self.assertEqual(self.slugs(context["universities"])[-1], "design")
        # Единственная программа с проходными — из исключённой области: витрины нет
        self.assertIsNone(context["featured"])

    def test_20_no_query_per_program(self):
        """Число запросов ленты не зависит от числа программ и вузов.

        Предел 18 у вошедшего: сессия и пользователь (2); профиль — тест, баллы, области, типы,
        «Мой список», лайки, программы лайкнутых вузов, интересы, предпочтения (9); все программы
        с проходными, предметами и их названиями (4); вузы со счётчиками (1); направления программ
        для меток областей (1); фигуры (1). Тест и области страница берёт из профиля, второй раз не читает.
        """
        program = self.program(self.a, self.phys, "Физика", SAFE)
        self.program(self.b, self.econ, "Экономика")
        user = self.login({"physics": ("on", "manual")})
        SavedProgram.objects.create(user=user, program=program)
        Favorite.objects.create(user=user, university=self.b)
        with self.assertNumQueries(18):
            self.client.get(reverse("feed"))

        for n in range(10):
            uni = University.objects.create(name=f"Вуз {n}", slug=f"u{n}", city="Томск")
            for k in range(5):
                self.program(uni, self.design, f"Дизайн {k}", SAFE + k)
        with self.assertNumQueries(18):
            self.client.get(reverse("feed"))


class HomeTests(PagesTestCase):
    def test_showcase_and_more_universities(self):
        extra = [University.objects.create(name=f"Вуз {n}", slug=f"u{n}", city="Томск") for n in range(6)]
        for u in extra:
            self.program(u, self.econ, "Экономика")
        self.program(self.b, self.phys, "Физика Б", SAFE)
        self.login({"economics": ("on", "manual")})
        context = self.client.get(reverse("home")).context
        universities = context["universities"]
        self.assertEqual(context["featured"]["program"].name, "Физика Б")
        self.assertEqual(universities[0].slug, "b")         # вуз витрины — выделенная карточка
        self.assertEqual(len(universities), 6)              # и пять в «Ещё вузы»
        self.assertNotIn("b", self.slugs(universities[1:]))  # без вуза из витрины

    def test_areas_my_interests_first(self):
        for n in range(3):
            self.program(self.a, self.econ, f"Экономика {n}")
        self.program(self.a, self.phys, "Физика")
        self.program(self.a, self.design, "Дизайн")
        guest = [a["code"] for a in self.client.get(reverse("home")).context["areas"]]
        self.assertEqual(guest[0], "economics")  # больше программ — выше

        self.login({"design": ("on", "quiz"), "physics": ("on", "manual")})
        areas = [a["code"] for a in self.client.get(reverse("home")).context["areas"]]
        self.assertEqual(areas, ["physics", "design", "economics"])  # физика 1.0, дизайн 0.7, остальные


class LeadTypesTests(PagesTestCase):
    """Ведущие типы профиля: все типы с отмеченными областями, без ограничения по количеству."""

    # Пять «Моих интересов» пяти разных типов, веса по убыванию
    FIVE = {
        "physics": ("on", "manual"),      # investigative 1.0
        "it": ("on", "manual"),           # realistic 1.0
        "economics": ("on", "quiz"),      # conventional 0.7
        "law": ("on", "quiz"),            # enterprising 0.7
        "design": ("off", "manual"),      # artistic — исключена, не считается
    }

    def test_lead_types_all_checked_types_by_weight_then_site_order(self):
        # Без теста: по весу (manual 1.0, quiz 0.7), при равенстве — порядок типов на сайте, не код
        p = self.profile(interests={**self.FIVE, "history": ("on", "quiz")})
        self.assertEqual(p.lead_types, ["realistic", "investigative", "social", "enterprising", "conventional"])
        self.assertEqual(self.profile().lead_types, [])

    def test_lead_types_with_quiz_by_test_percent(self):
        from apps.recs.tests.test_scoring import quiz_result

        result = quiz_result(["conventional"], ["economics"])
        result.scores = {"realistic": 40, "investigative": 70, "artistic": 10, "social": 90,
                         "enterprising": 55, "conventional": 80}
        p = self.profile(interests=self.FIVE, quiz=result)
        # Социальный — 90%, но его областей не отмечено: не ведущий
        self.assertEqual(p.lead_types, ["conventional", "investigative", "enterprising", "realistic"])

    def test_home_dots_and_card_tags_from_lead_types(self):
        for direction, name in [(self.phys, "Физика"), (self.cs, "IT"), (self.econ, "Экономика"),
                                (self.design, "Дизайн")]:
            self.program(self.a, direction, name, SAFE)
        law = Direction.objects.create(code="40.03.01", name="Юриспруденция")
        self.program(self.b, law, "Право")
        self.program(self.b, self.design, "Дизайн Б")
        self.login(self.FIVE)

        home = self.client.get(reverse("home"))
        areas = {a["code"]: a["lead"] for a in home.context["areas"]}
        self.assertEqual(areas, {"physics": True, "it": True, "economics": True, "law": True, "design": False})
        html = home.content.decode()
        dots = set(re.findall(r'list__row[^"]* c--(\w+)', html))
        self.assertEqual(dots, {"investigative", "realistic", "conventional", "enterprising"})  # все отмеченные

    def test_tags_all_checked_areas_any_number_of_types(self):
        """Метки вузов — все отмеченные области, без ограничения «не больше трёх типов»."""
        law = Direction.objects.create(code="40.03.01", name="Юриспруденция")
        # В карточке до трёх областей: раскладываем по двум вузам
        self.program(self.a, self.phys, "Физика", SAFE)
        self.program(self.a, self.cs, "IT", SAFE)
        self.program(self.a, self.design, "Дизайн")
        self.program(self.b, self.econ, "Экономика", SAFE)
        self.program(self.b, law, "Право", SAFE)
        self.login(self.FIVE)  # четыре отмеченные области четырёх типов, дизайн — «не моё»
        feed = self.client.get(reverse("feed"))
        self.assertEqual(sorted(feed.context["lead_areas"]), ["economics", "it", "law", "physics"])
        tags = set(re.findall(r'tag tag--area c--(\w+)', feed.content.decode()))
        self.assertEqual(tags, {"investigative", "realistic", "conventional", "enterprising"})
        self.assertIn('<span class="tag">Дизайн и искусство</span>', feed.content.decode())

    def test_unchecked_area_of_lead_type_stays_gray(self):
        """Отмечена Математика (организатор) — метка «Экономика и финансы» того же типа серая."""
        math = Direction.objects.create(code="01.03.01", name="Математика")
        self.program(self.a, math, "Математика", SAFE)
        self.program(self.a, self.econ, "Экономика")
        self.login({"math": ("on", "manual")})
        for url in [reverse("home"), reverse("feed")]:
            response = self.client.get(url)
            html = response.content.decode()
            with self.subTest(url=url):
                self.assertEqual(response.context["lead_areas"], ["math"])
                self.assertIn('<span class="tag tag--area c--conventional">Математика и анализ данных</span>', html)
                self.assertIn('<span class="tag">Экономика и финансы</span>', html)

    def test_guest_without_interests_neutral(self):
        self.program(self.a, self.phys, "Физика", SAFE)
        html = self.client.get(reverse("home")).content.decode()
        self.assertNotRegex(html, r'(?:list__row[^"]*|tag tag--area) c--')
        self.assertIn('<span class="dot" aria-hidden="true"></span>', html)  # точки есть, серые


class ScreenColorsTests(PagesTestCase):
    """Фигуры, витрина и полосы — из того же набора ведущих типов (план, 16)."""


    def colors(self, html):
        return set(re.findall(r'\bc--(\w+)', html))

    def test_manual_interests_without_quiz_keep_quiz_card(self):
        self.program(self.a, self.phys, "Физика", SAFE)
        self.login({"physics": ("on", "manual")})
        response = self.client.get(reverse("home"))
        self.assertEqual(response.context["figure_areas"], ["physics"])  # фигуры по интересам
        self.assertFalse(response.context["has_quiz"])
        self.assertContains(response, 'class="card span-m home-quiz"')   # карточка теста на месте

    def test_featured_neutral_when_not_lead_type(self):
        self.program(self.b, self.econ, "Экономика", SAFE)  # витрина — экономика (организатор)
        self.login({"physics": ("on", "manual")})
        feed = self.client.get(reverse("feed"))
        self.assertEqual(feed.context["featured"]["program"].name, "Экономика")
        self.assertIsNone(feed.context["featured_type_code"])
        self.assertNotIn("conventional", self.colors(feed.content.decode()))

    def test_bars_all_lead_types_and_figures_three_types_max(self):
        from apps.quiz.testing import make_quiz_result

        for direction, name in [(self.phys, "Физика"), (self.cs, "IT"), (self.econ, "Экономика"),
                                (self.design, "Дизайн")]:
            self.program(self.a, direction, name, SAFE)
        user = self.login(LeadTypesTests.FIVE)
        make_quiz_result(user, ["artistic"], ["design", "media", "philology"])  # тест — творец, а ведущие — из интересов
        feed = self.client.get(reverse("feed")).content.decode()
        bars = set(re.findall(r'class="bar c--(\w+)', feed))
        self.assertEqual(bars, {"investigative", "realistic", "conventional", "enterprising"})
        self.assertNotRegex(feed, r'class="bar c--artistic')  # творец не ведущий — полоса серая
        for url in [reverse("home"), reverse("feed")]:
            html = self.client.get(url).content.decode()
            with self.subTest(url=url):
                figures = set(re.findall(r'class="fig [^"]*c--(\w+)', html))
                self.assertLessEqual(len(figures), 3)  # фигуры — не больше трёх цветов (визуальный план 1.3)

    # Баг 05.10.2026: восемь областей пяти типов, всё вручную (веса равны), тест как у Глеба
    EIGHT = {code: ("on", "manual") for code in
             ["it", "physics", "math", "economics", "philology", "design", "management", "law"]}
    SCORES = {"realistic": 79, "investigative": 67, "conventional": 60, "enterprising": 47,
              "artistic": 23, "social": 23}

    def test_five_manual_types_all_bars_colored_title_in_test_order(self):
        from apps.quiz.testing import make_quiz_result

        self.program(self.a, self.cs, "IT", SAFE)
        user = self.login(self.EIGHT)
        make_quiz_result(user, ["realistic", "investigative"], ["engineering", "medicine"], scores=self.SCORES)
        feed = self.client.get(reverse("feed"))
        html = feed.content.decode()
        self.assertEqual(feed.context["lead_types"],
                         ["realistic", "investigative", "conventional", "enterprising", "artistic"])
        bars = set(re.findall(r'class="bar c--(\w+)', html))
        self.assertEqual(bars, {"realistic", "investigative", "conventional", "enterprising", "artistic"})
        self.assertNotRegex(html, r'class="bar c--social')  # социальный: областей не отмечено — серый
        self.assertContains(feed, '<p class="feed-result__lead">'
                                  "Практик, исследователь, организатор, предприниматель и творец</p>")
        # Фигуры — первые три ведущих типа по порядку полос, а не по алфавиту кода
        figures = set(re.findall(r'class="fig [^"]*c--(\w+)', html))
        self.assertEqual(figures, {"realistic", "investigative", "conventional"})

        profile = self.client.get(reverse("profile")).content.decode()
        bars = set(re.findall(r'class="bar c--(\w+)', profile))
        self.assertEqual(bars, {"realistic", "investigative", "conventional", "enterprising", "artistic"})

    def test_high_test_percent_without_checked_area_stays_gray(self):
        from apps.quiz.testing import make_quiz_result

        user = self.login({"it": ("on", "manual")})
        make_quiz_result(user, ["social"], ["psychology"], scores={**self.SCORES, "social": 95})
        feed = self.client.get(reverse("feed"))
        self.assertEqual(feed.context["lead_types"], ["realistic"])
        self.assertContains(feed, '<p class="feed-result__lead">Практик</p>')
        self.assertNotRegex(feed.content.decode(), r'class="bar c--social')

    def test_feed_lead_names_without_comment_text(self):
        from apps.quiz.testing import make_quiz_result

        self.program(self.a, self.cs, "IT", SAFE)
        user = self.login({"it": ("on", "manual")})
        make_quiz_result(user, ["realistic"], ["it"])
        response = self.client.get(reverse("feed"))
        self.assertContains(response, '<p class="feed-result__lead">Практик</p>')
        self.assertNotContains(response, "cycle сдвигается")  # комментарий шаблона не вылез на страницу
        self.assertNotContains(response, "{#")

    def test_featured_neutral_when_area_not_checked_same_type(self):
        math = Direction.objects.create(code="01.03.01", name="Математика")
        self.program(self.a, math, "Математика")
        self.program(self.b, self.econ, "Экономика", SAFE)  # витрина — экономика, тип тот же, что у математики
        self.login({"math": ("on", "manual")})
        feed = self.client.get(reverse("feed"))
        self.assertEqual(feed.context["featured"]["program"].name, "Экономика")
        self.assertIsNone(feed.context["featured_type_code"])

    def test_featured_colored_when_area_checked(self):
        self.program(self.b, self.econ, "Экономика", SAFE)
        self.login({"economics": ("on", "manual")})
        self.assertEqual(self.client.get(reverse("feed")).context["featured_type_code"], "conventional")

    def test_guest_without_interests_featured_neutral(self):
        self.program(self.a, self.phys, "Физика", SAFE)
        feed = self.client.get(reverse("feed"))
        self.assertIsNone(feed.context["featured_type_code"])  # область не отмечена — без цвета
        self.assertEqual(feed.context["figure_areas"], [])     # смесь
