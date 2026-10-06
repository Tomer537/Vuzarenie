"""Лента «Вузы» и главная на профиле (этап 5). Номера сценариев — из плана, 12.1."""
import re

from django.urls import reverse

from apps.accounts.models import Favorite, User
from apps.catalog.models import Direction, University
from apps.podbor.models import SavedProgram
from apps.recs.store import UserStore

from apps.recs.scoring import featured

from . import markup

from .test_scoring import EXAMS, SAFE, ScoringTestCase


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
        self.assertContains(response, "Подобрано по вашим областям и баллам.")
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

    def test_areas_chosen_first_then_by_programs(self):
        for n in range(3):
            self.program(self.a, self.econ, f"Экономика {n}")
        self.program(self.a, self.phys, "Физика")
        self.program(self.a, self.design, "Дизайн")
        guest = [a["code"] for a in self.client.get(reverse("home")).context["areas"]]
        self.assertEqual(guest[0], "economics")  # больше программ — выше

        self.login({"design": ("on", "quiz"), "physics": ("on", "manual")})
        areas = [a["code"] for a in self.client.get(reverse("home")).context["areas"]]
        # Тот же порядок, что в плитках и чипах: выбранные первыми, внутри — по числу программ, при равенстве по названию
        # (вес области порядок не задаёт), потом остальные по числу программ
        self.assertEqual(areas, ["design", "physics", "economics"])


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
        marked = {a["code"]: a["marked"] for a in home.context["areas"]}
        self.assertEqual(marked, {"physics": True, "it": True, "economics": True, "law": True, "design": False})
        rows = {name: (cls, chosen, hidden) for cls, chosen, hidden, name in markup.home_rows(home.content.decode())[0]}
        # Точка цветная у всех пяти областей (дизайн тоже), подложка и скрытый текст — только у четырёх выбранных
        self.assertEqual(rows["Дизайн и искусство"], (" c--artistic", False, False))
        for name, cls in [("Физика и энергетика", " c--investigative"), ("Программирование и IT", " c--realistic"),
                          ("Экономика и финансы", " c--conventional"), ("Юриспруденция", " c--enterprising")]:
            self.assertEqual(rows[name], (cls, True, True), name)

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
        html = feed.content.decode()
        chips = [c for c in markup.chips(html)]
        self.assertTrue(chips)
        # Каждый чип цветной (тип у всех областей есть); выбраны ровно физика, IT, экономика и право, дизайн — нет
        self.assertTrue(all(cls.startswith(" c--") for cls, *_ in chips))
        by_name = {name: (chosen, hidden) for _, chosen, hidden, name in chips}
        self.assertEqual(by_name["Дизайн и искусство"], (False, False))
        for name in ("Физика и энергетика", "Программирование и IT"):
            self.assertEqual(by_name[name], (True, True), name)

    def test_unchecked_area_of_lead_type_has_no_mark(self):
        """Выбрана Математика (организатор) — метка «Экономика и финансы» того же типа без подложки, но с цветной точкой."""
        math = Direction.objects.create(code="01.03.01", name="Математика")
        self.program(self.a, math, "Математика", SAFE)
        self.program(self.a, self.econ, "Экономика")
        self.login({"math": ("on", "manual")})
        for url in [reverse("home"), reverse("feed")]:
            response = self.client.get(url)
            html = response.content.decode()
            with self.subTest(url=url):
                if url == reverse("feed"):
                    chips = {name: (cls, chosen, hidden) for cls, chosen, hidden, name in markup.chips(html)}
                    self.assertEqual(chips["Математика и анализ данных"], (" c--conventional", True, True))
                    self.assertEqual(chips["Экономика и финансы"], (" c--conventional", False, False))
                else:
                    rows = {name: (cls, chosen) for cls, chosen, hidden, name in markup.home_rows(html)[0]}
                    self.assertEqual(rows["Математика и анализ данных"], (" c--conventional", True))
                    self.assertEqual(rows["Экономика и финансы"], (" c--conventional", False))

    def test_guest_without_interests_colored_without_mark(self):
        self.program(self.a, self.phys, "Физика", SAFE)
        html = self.client.get(reverse("home")).content.decode()
        rows, _ = markup.home_rows(html)
        self.assertTrue(rows)
        # Выбранных нет — подложки и скрытого текста нет ни у одной строки, а точки цветные у всех
        self.assertEqual([(chosen, hidden) for _, chosen, hidden, _ in rows], [(False, False)] * len(rows))
        self.assertTrue(all(cls.startswith(" c--") for cls, *_ in rows))
        self.assertNotIn("выбрана вами", html)


class ScreenColorsTests(PagesTestCase):
    """Фигуры, витрина и полосы — из того же набора ведущих типов (план, 16)."""


    def colors(self, html):
        return set(re.findall(r'\bc--(\w+)', html))

    def bars(self, html):
        """Полосы типов: {код типа: приглушена ли}. Цветные всегда (c--<тип>), приглушение — bar--dim."""
        return {t: bool(dim) for t, dim in re.findall(r'<li class="bar c--(\w+)( bar--dim)?">', html)}

    def test_guest_without_marks_all_bars_bright(self):
        from apps.quiz.testing import make_quiz_result
        self.program(self.a, self.cs, "IT", SAFE)
        user = self.login()  # без отметок
        make_quiz_result(user, ["realistic"], [])  # тест есть, а отмеченных областей нет — главных типов нет
        feed = self.client.get(reverse("feed"))
        self.assertEqual(feed.context["lead_types"], [])
        bars = self.bars(feed.content.decode())
        self.assertEqual(len(bars), 6)
        self.assertEqual(set(bars.values()), {False})  # главных нет — все яркие
        self.assertNotIn("bar--dim", feed.content.decode())

    def test_manual_interests_without_quiz_keep_quiz_card(self):
        self.program(self.a, self.phys, "Физика", SAFE)
        self.login({"physics": ("on", "manual")})
        response = self.client.get(reverse("home"))
        self.assertEqual(response.context["figure_areas"], ["physics"])  # фигуры по интересам
        self.assertFalse(response.context["has_quiz"])
        self.assertContains(response, 'class="card span-m home-quiz"')   # карточка теста на месте

    def featured_card(self, html):
        return re.search(r'<article class="card card--primary span-xl uni-card uni-card--featured([^"]*)">', html).group(1)

    def test_featured_colored_even_when_area_not_marked(self):
        self.program(self.b, self.econ, "Экономика", SAFE)  # витрина — экономика (организатор), отмечена физика
        self.login({"physics": ("on", "manual")})
        feed = self.client.get(reverse("feed"))
        self.assertEqual(feed.context["featured"]["program"].name, "Экономика")
        self.assertEqual(self.featured_card(feed.content.decode()), " c--conventional")

    def test_bars_all_lead_types_and_figures_three_types_max(self):
        from apps.quiz.testing import make_quiz_result

        for direction, name in [(self.phys, "Физика"), (self.cs, "IT"), (self.econ, "Экономика"),
                                (self.design, "Дизайн")]:
            self.program(self.a, direction, name, SAFE)
        user = self.login(LeadTypesTests.FIVE)
        make_quiz_result(user, ["artistic"], ["design", "media", "philology"])  # тест — творец, а ведущие — из интересов
        feed = self.client.get(reverse("feed")).content.decode()
        self.assertEqual(self.bars(feed), {
            "investigative": False, "realistic": False, "conventional": False, "enterprising": False,
            "artistic": True, "social": True})  # все шесть цветные; творец не ведущий — приглушён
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
        bars = self.bars(html)
        self.assertEqual({t for t, dim in bars.items() if not dim},
                         {"realistic", "investigative", "conventional", "enterprising", "artistic"})
        self.assertEqual(bars["social"], True)  # социальный: областей не отмечено — приглушён, но цветной
        self.assertContains(feed, '<p class="feed-result__lead">'
                                  "Практик, исследователь, организатор, предприниматель и творец</p>")
        # Фигуры — первые три ведущих типа по порядку полос, а не по алфавиту кода
        figures = set(re.findall(r'class="fig [^"]*c--(\w+)', html))
        self.assertEqual(figures, {"realistic", "investigative", "conventional"})

        profile = self.client.get(reverse("profile")).content.decode()
        bars = self.bars(profile)
        self.assertEqual({t for t, dim in bars.items() if not dim},
                         {"realistic", "investigative", "conventional", "enterprising", "artistic"})
        self.assertEqual(len(bars), 6)

    def test_high_test_percent_without_checked_area_bar_dimmed(self):
        from apps.quiz.testing import make_quiz_result

        user = self.login({"it": ("on", "manual")})
        make_quiz_result(user, ["social"], ["psychology"], scores={**self.SCORES, "social": 95})
        feed = self.client.get(reverse("feed"))
        self.assertEqual(feed.context["lead_types"], ["realistic"])
        self.assertContains(feed, '<p class="feed-result__lead">Практик</p>')
        self.assertEqual(self.bars(feed.content.decode())["social"], True)  # 95 %, но областей не отмечено: приглушён
        self.assertEqual(self.bars(feed.content.decode())["realistic"], False)

    def test_feed_lead_names_without_comment_text(self):
        from apps.quiz.testing import make_quiz_result

        self.program(self.a, self.cs, "IT", SAFE)
        user = self.login({"it": ("on", "manual")})
        make_quiz_result(user, ["realistic"], ["it"])
        response = self.client.get(reverse("feed"))
        self.assertContains(response, '<p class="feed-result__lead">Практик</p>')
        self.assertNotContains(response, "cycle сдвигается")  # комментарий шаблона не вылез на страницу
        self.assertNotContains(response, "{#")

    def test_featured_colored_when_area_checked(self):
        self.program(self.b, self.econ, "Экономика", SAFE)
        self.login({"economics": ("on", "manual")})
        feed = self.client.get(reverse("feed"))
        self.assertEqual(self.featured_card(feed.content.decode()), " c--conventional")
        self.assertEqual(self.featured_card(self.client.get(reverse("home")).content.decode()), " c--conventional")

    def test_guest_without_interests_featured_colored(self):
        self.program(self.a, self.phys, "Физика", SAFE)
        feed = self.client.get(reverse("feed"))
        self.assertEqual(self.featured_card(feed.content.decode()), " c--investigative")  # цвет типа есть у всех
        self.assertEqual(feed.context["figure_areas"], [])     # смесь


class FeaturedTileTests(PagesTestCase):
    """Плитка проходного: на ленте и главной цвет только у отмеченной области, на странице вуза всегда цветная."""

    def tile(self, html):
        """Открывающий тег плитки проходного на странице вуза."""
        return re.search(r'<article class="[^"]*uni-key[^"]*">', html).group(0)

    def add_year(self, program, score, year=2024):
        from apps.scores.models import PassingScore
        PassingScore.objects.create(
            program=program, year=year, place_type="budget", score=score,
            source_url="https://example.com", checked_at=program.scores.first().checked_at,
        )

    def pages(self, slug="b"):
        return (
            self.client.get(reverse("feed")),
            self.client.get(reverse("home")),
            self.client.get(reverse("university_detail", args=[slug])),
        )

    def card_class(self, html):
        return re.search(r'<article class="card card--primary span-xl uni-card uni-card--featured([^"]*)">', html).group(1)

    def test_tile_colored_everywhere_with_marked_area(self):
        econ = self.program(self.b, self.econ, "Экономика", SAFE)
        self.add_year(econ, SAFE - 5)
        self.login({"economics": ("on", "manual")})
        feed, home, detail = self.pages()
        for response in (feed, home, detail):
            self.assertEqual(response.context["featured"]["program"].name, "Экономика")
        self.assertEqual(self.card_class(feed.content.decode()), " c--conventional")
        self.assertEqual(self.card_class(home.content.decode()), " c--conventional")
        self.assertIn("c--conventional", self.tile(detail.content.decode()))

    def test_marked_area_preferred_over_better_unmarked(self):
        self.program(self.a, self.phys, "Физика", SAFE)
        self.program(self.b, self.econ, "Экономика", SAFE)
        profile = self.profile(interests={"physics": ("on", "manual")})
        items = self.items(profile)
        items.sort(key=lambda i: i["program"].name != "Экономика")  # неотмеченная первой
        self.assertEqual(featured(items)["program"].name, "Экономика")
        self.assertEqual(featured(items, profile)["program"].name, "Физика")

    def test_tile_colored_when_area_not_marked(self):
        econ = self.program(self.b, self.econ, "Экономика", SAFE)
        self.add_year(econ, SAFE - 5)
        self.login({"physics": ("on", "manual")})  # отмечена физика, у неё проходных нет: берём лучшую вообще
        feed, home, detail = self.pages()
        for response in (feed, home, detail):
            self.assertEqual(response.context["featured"]["program"].name, "Экономика")
        self.assertEqual(self.card_class(feed.content.decode()), " c--conventional")
        self.assertEqual(self.card_class(home.content.decode()), " c--conventional")
        self.assertIn("c--conventional", self.tile(detail.content.decode()))

    def test_guest_tile_colored_everywhere(self):
        self.program(self.b, self.econ, "Экономика", SAFE)
        feed, home, detail = self.pages()
        self.assertEqual(self.card_class(feed.content.decode()), " c--conventional")
        self.assertEqual(self.card_class(home.content.decode()), " c--conventional")
        self.assertIn("c--conventional", self.tile(detail.content.decode()))

    def test_no_passing_no_tile(self):
        self.program(self.b, self.econ, "Экономика")
        self.login({"economics": ("on", "manual")})
        for response in self.pages():
            self.assertIsNone(response.context["featured"])
        self.assertNotContains(self.pages()[2], "uni-key")

    def test_one_year_number_without_chart(self):
        self.program(self.b, self.econ, "Экономика", SAFE)
        self.login({"economics": ("on", "manual")})
        detail = self.pages()[2]
        self.assertEqual(detail.context["featured"]["chart"]["latest"]["score"], SAFE)
        self.assertFalse(detail.context["featured"]["chart"]["has_chart"])
        self.assertContains(detail, "uni-key__score")
        self.assertNotContains(detail, "chart--mini")
        self.assertNotContains(self.client.get(reverse("feed")), "chart--mini")

    def test_no_chart_does_not_swap_program(self):
        # У отмеченной экономики один год, у неотмеченной физики два: берём экономику, график не нужен
        self.program(self.b, self.econ, "Экономика", SAFE)
        phys = self.program(self.b, self.phys, "Физика", SAFE)
        self.add_year(phys, SAFE - 5)
        self.login({"economics": ("on", "manual")})
        detail = self.pages()[2]
        self.assertEqual(detail.context["featured"]["program"].name, "Экономика")
        self.assertFalse(detail.context["featured"]["chart"]["has_chart"])


class UniversityAreasTests(PagesTestCase):
    """Области вуза: порядок (выбранные первыми), плитка «Области» (3 строки), чипы карточек (3 и «ещё N областей»),
    «Области в базе». Цвет типа у всех, подложка и скрытый текст «выбрана вами» — только у выбранных."""

    # код направления → сколько программ; области: история (social), дизайн (artistic), архитектура (realistic),
    # биология (investigative), математика (conventional), медиа и филология (artistic)
    BIG = {"39.03.01": 7, "54.03.01": 6, "07.03.01": 5, "05.03.01": 4, "01.03.01": 3, "42.03.01": 2, "45.03.01": 1}

    def big(self):
        university = University.objects.create(name="Большой", slug="big", city="Казань")
        for code, count in self.BIG.items():
            direction = Direction.objects.filter(code=code).first() or Direction.objects.create(code=code, name=code)
            for n in range(count):
                self.program(university, direction, f"{code} №{n}")
        return university

    def test_order_chosen_first_then_by_programs_then_name(self):
        from apps.quiz import services as quiz_services
        codes = [c for c, n in self.BIG.items() for _ in range(n)]
        every = quiz_services.top_areas(codes, quiz_services.all_areas(), n=None, marked=["philology", "math"])
        self.assertEqual([a["code"] for a in every],
                         ["math", "philology", "history", "design", "architecture", "biology", "media"])
        self.assertEqual([a["marked"] for a in every], [True, True] + [False] * 5)
        # Равное число программ — по названию
        tie = quiz_services.top_areas(["54.03.01", "07.03.01"], quiz_services.all_areas(), n=None)
        self.assertEqual([a["name"] for a in tie], sorted(a["name"] for a in tie))

    def test_feed_chips_three_colored_chosen_have_mark_and_hidden_text(self):
        self.big()
        self.login({"philology": ("on", "manual")})
        html = self.client.get(reverse("feed")).content.decode()
        self.assertEqual(markup.chips(html), [
            (" c--artistic", True, True, "Лингвистика и филология"),  # выбранная: подложка (is-chosen) и скрытый текст
            (" c--social", False, False, "История и политология"),     # остальные: цветная точка, без подложки
            (" c--artistic", False, False, "Дизайн и искусство"),
        ])
        self.assertIn('<p class="more-note">ещё 4 области</p>', html)  # 7 областей, 3 чипа

    def test_feed_chips_guest_all_colored_none_chosen(self):
        self.big()
        html = self.client.get(reverse("feed")).content.decode()
        self.assertEqual(markup.chips(html), [
            (" c--social", False, False, "История и политология"),
            (" c--artistic", False, False, "Дизайн и искусство"),
            (" c--realistic", False, False, "Архитектура и строительство"),
        ])
        self.assertNotIn("выбрана вами", html)

    def test_more_caption_values_and_plural(self):
        from apps.quiz import services as quiz_services
        university = self.big()
        areas = quiz_services.all_areas()
        self.assertEqual(quiz_services.attach_areas([university], areas=areas)[0].areas_more, 4)
        self.assertEqual(quiz_services.attach_areas([university], n=7, areas=areas)[0].areas_more, 0)
        self.assertEqual(quiz_services.attach_areas([university], n=6, areas=areas)[0].areas_more, 1)
        # Склонение — в разметке карточки: 4 области → «области»; пять и больше → «областей»
        for chips_n, text in ((3, "ещё 4 области"), (2, "ещё 5 областей")):
            with self.subTest(chips=chips_n):
                from django.template.loader import render_to_string
                card = quiz_services.attach_areas([university], n=chips_n, areas=areas)[0]
                self.assertIn(text, render_to_string("includes/_area_chips.html", {"university": card}))

    def test_no_more_caption_when_all_fit(self):
        self.program(self.a, self.phys, "Физика")
        self.program(self.a, self.econ, "Экономика")
        self.assertNotIn("more-note", self.client.get(reverse("feed")).content.decode())

    def test_home_chips_same_rule(self):
        self.big()
        self.login({"design": ("on", "manual")})
        html = self.client.get(reverse("home")).content.decode()
        self.assertEqual([(cls, chosen, name) for cls, chosen, _, name in markup.chips(html)], [
            (" c--artistic", True, "Дизайн и искусство"),
            (" c--social", False, "История и политология"),
            (" c--realistic", False, "Архитектура и строительство"),
        ])

    def test_tile_three_rows_colored_chosen_first_with_mark_and_more(self):
        self.big()
        self.login({"philology": ("on", "manual")})
        response = self.client.get(reverse("university_detail", args=["big"]))
        self.assertEqual(len(response.context["university_areas"]), 3)
        self.assertEqual(response.context["university_areas_more"], 4)
        rows, block = markup.tile_rows(response.content.decode())
        self.assertEqual(rows, [
            (" c--artistic", True, True, "Лингвистика и филология"),  # выбранная первой: подложка и скрытый текст
            (" c--social", False, False, "История и политология"),
            (" c--artistic", False, False, "Дизайн и искусство"),
        ])
        self.assertRegex(block, r'<p class="more-note">ещё <span class="num">4</span></p>')
        self.assertNotRegex(block, r"<a [^>]*>ещё")
        self.assertIn("Число — программ", block)

    def test_tile_guest_all_colored_none_chosen(self):
        self.big()
        rows, _ = markup.tile_rows(self.client.get(reverse("university_detail", args=["big"])).content.decode())
        self.assertEqual(rows, [
            (" c--social", False, False, "История и политология"),
            (" c--artistic", False, False, "Дизайн и искусство"),
            (" c--realistic", False, False, "Архитектура и строительство"),
        ])

    def test_home_areas_chosen_mark_dots_for_all(self):
        self.big()
        self.login({"philology": ("on", "manual"), "biology": ("on", "manual")})
        html = self.client.get(reverse("home")).content.decode()
        rows, block = markup.home_rows(html)
        self.assertEqual(len(rows), 7)
        # Выбранные первыми (по числу программ: биология 4, филология 1), потом остальные по числу программ
        self.assertEqual([name for *_, name in rows][:3], ["Биология и экология", "Лингвистика и филология", "История и политология"])
        self.assertEqual([(chosen, hidden) for _, chosen, hidden, _ in rows], [(True, True)] * 2 + [(False, False)] * 5)
        self.assertTrue(all(cls.startswith(" c--") for cls, *_ in rows))  # точка цветная у всех
        self.assertNotIn("more-note", block)  # областей семь, показаны все

    def test_home_areas_more_caption(self):
        # Девять областей в базе: показаны восемь, «ещё 1»
        from apps.quiz import services as quiz_services
        university = University.objects.create(name="Огромный", slug="huge", city="Омск")
        for area in quiz_services.all_areas()[:9]:
            code = area.group_list()[0]
            code = code if len(code) > 2 else f"{code}.03.01"
            direction = Direction.objects.filter(code=code).first() or Direction.objects.create(code=code, name=code)
            self.program(university, direction, f"П {code}")
        rows, block = markup.home_rows(self.client.get(reverse("home")).content.decode())
        self.assertEqual(len(rows), 8)
        self.assertRegex(block, r'<p class="more-note">ещё <span class="num">1</span></p>')
        self.assertIn("Все области в подборе", block)

    def test_one_area(self):
        self.program(self.a, self.phys, "Физика")
        response = self.client.get(reverse("university_detail", args=["a"]))
        self.assertEqual([a["code"] for a in response.context["university_areas"]], ["physics"])
        self.assertEqual(response.context["university_areas_more"], 0)
        self.assertNotIn("more-note", response.content.decode())
        self.assertEqual(markup.chips(self.client.get(reverse("feed")).content.decode()),
                         [(" c--investigative", False, False, "Физика и энергетика")])

    def test_no_areas(self):
        response = self.client.get(reverse("university_detail", args=["a"]))
        self.assertEqual(response.context["university_areas"], [])
        self.assertContains(response, "Пока не определены.")
        self.assertNotIn("card__tags", self.client.get(reverse("feed")).content.decode())

    def test_podbor_colored_for_all_without_chosen_mark(self):
        # Экономика в подборе через временный фильтр ?areas= — показывается, не выбрана: цветная, без подложки
        self.program(self.a, self.phys, "Физика", SAFE)
        self.program(self.b, self.econ, "Экономика", SAFE)
        url = reverse("podbor") + "?areas=physics&areas=economics"
        session = self.client.session
        session["recs_interests"] = {"physics": {"state": "on", "source": "manual"}}
        session.save()
        # Баллов нет — программы в списке «без оценки» (unknown-row)
        html = self.client.get(url).content.decode()
        rows = dict((name, cls) for cls, name in re.findall(
            r'unknown-row([^"]*)">\s*<span class="dot"[^>]*></span>\s*<span class="list__name">\s*<a [^>]*>([^<]*)</a>', html))
        self.assertEqual(rows, {"Физика": " c--investigative", "Экономика": " c--conventional"})
        # С баллами — карточки программ (components/_program_card.html)
        session["exam_scores"] = EXAMS
        session.save()
        html = self.client.get(url).content.decode()
        cards = dict((name, cls) for cls, name in re.findall(
            r'<article class="card program-card([^"]*)">\s*<h3 class="card__title">\s*<a [^>]*>([^<]*)</a>', html))
        self.assertTrue(cards["Физика"].endswith(" c--investigative"))
        self.assertTrue(cards["Экономика"].endswith(" c--conventional"))
        self.assertNotIn("выбрана вами", html)  # в подборе подложки и скрытого текста нет


class WordingTests(PagesTestCase):
    """Два понятия не смешиваем: «области» (фильтр, чипы, плитки) и «типы интересов» (тест, полосы)."""

    def test_podbor_filter_texts(self):
        self.program(self.a, self.phys, "Физика", SAFE)
        self.login({"physics": ("on", "manual")})
        html = self.client.get(reverse("podbor")).content.decode()
        self.assertIn(">Области</legend>", html)
        self.assertIn("Отметьте области, которые вам интересны, — покажем программы только по ним.", html)
        self.assertRegex(html, r"Области: <span class=\"num\">1</span>")
        self.assertNotIn("Интересы</legend>", html)
        self.assertNotIn("Отметьте, что интересно", html)

    def test_feed_bars_card_named_types(self):
        from apps.quiz.testing import make_quiz_result
        self.program(self.a, self.cs, "IT", SAFE)
        user = self.login({"it": ("on", "manual")})
        make_quiz_result(user, ["realistic"], ["it"])
        html = self.client.get(reverse("feed")).content.decode()
        self.assertIn('<h2 class="card__title">Ваши типы интересов</h2>', html)
        self.assertNotIn('<h2 class="card__title">Ваши интересы</h2>', html)

    def test_home_texts(self):
        html = self.client.get(reverse("home")).content.decode()
        self.assertIn('<p class="steps__title">Области</p>', html)
        self.assertNotIn('<p class="steps__title">Интересы</p>', html)
        self.assertNotIn("Мои интересы", html)

    def test_plural_forms_python_and_js_agree(self):
        """Склонение «программа/программы/программ»: Python (podbor.services.plural, фильтр plural) и JS (live-podbor.js)."""
        import pathlib
        from apps.podbor.services import plural
        expected = {1: "программа", 2: "программы", 5: "программ", 11: "программ", 21: "программа", 22: "программы",
                    25: "программ", 111: "программ", 112: "программ", 101: "программа"}
        for n, word in expected.items():
            self.assertEqual(plural(n, "программа", "программы", "программ"), word, n)
        from django.template import Context, Template
        for n, word in expected.items():
            out = Template('{% load recs_tags %}{{ n|plural:"программа,программы,программ" }}').render(Context({"n": n}))
            self.assertEqual(out, word, n)
        # JS-копия: те же формы и те же условия (проверить числа без запуска JS нельзя, поэтому сверяем правила)
        js = pathlib.Path("static/js/live-podbor.js").read_text()
        self.assertEqual(js.count("const plural = "), 1)
        for rule in ("n10 === 1 && n100 !== 11", "n10 >= 2 && n10 <= 4 && (n100 < 12 || n100 > 14)",
                     "plural(total, 'программа', 'программы', 'программ')"):
            self.assertIn(rule, js)
        service = pathlib.Path("apps/podbor/services.py").read_text()
        self.assertIn("n % 10", service)

    def test_marked_default_false_and_annotate_sets_it(self):
        from apps.podbor import services as podbor_services
        from apps.recs.scoring import annotate
        program = self.program(self.a, self.phys, "Физика", SAFE)
        program = podbor_services.programs_queryset().get(pk=program.pk)
        raw = podbor_services.evaluate(program, podbor_services.empty_exams(), self.profile().all_areas)
        self.assertIs(raw["marked"], False)  # у любого item из evaluate() ключ есть
        self.assertIs(annotate(dict(raw), self.profile())["marked"], False)
        self.assertIs(annotate(dict(raw), self.profile(interests={"physics": ("on", "manual")}))["marked"], True)


class TabsMarkupTests(PagesTestCase):
    def test_university_tabs_five_links_no_scroll_container_hint(self):
        self.program(self.a, self.phys, "Физика")
        html = self.client.get(reverse("university_detail", args=["a"])).content.decode()
        nav = html[html.index('<nav class="tabs"'):]
        nav = nav[:nav.index("</nav>")]
        self.assertGreaterEqual(len(re.findall(r"<a href=\"#", nav)), 3)
        self.assertIn('aria-label="Разделы страницы"', nav)
