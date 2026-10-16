"""Лента «Вузы», стартовая главная и инструкция. Номера сценариев — из плана, 12.1."""
import re

from django.urls import reverse

from apps.accounts.models import Favorite, User
from apps.catalog.models import Direction, University
from apps.podbor.models import SavedProgram
from apps.podbor.services import save_user_exams
from apps.recs.store import UserStore

from apps.recs.scoring import featured
from apps.scores.models import ProgramSubject

from . import markup

from .test_scoring import DREAM, EXAMS, LOW, REAL, SAFE, ScoringTestCase


class PagesTestCase(ScoringTestCase):
    def login(self, interests=None):
        user = User.objects.create_user(email="u@example.com", password="pass12345!")
        for code, (state, source) in (interests or {}).items():
            UserStore(user).set(code, state, source)
        self.client.force_login(user)
        return user

    def slugs(self, universities):
        return [u.slug for u in universities]

    # Ведущие типы, их подпись и витрина больше не выводятся на ленте (docs/redesign-v5/PROMPT.md, 6.6):
    # типы показывает профиль, остальное проверяем функциями apps.recs.scoring напрямую
    def lead_types(self):
        return self.client.get(reverse("profile")).context["lead_types"]

    def lead_title(self):
        from apps.quiz.models import InterestType
        from apps.recs.scoring import lead_title
        return lead_title(self.lead_types(), {t.code: t.name for t in InterestType.objects.all()})

    def chips_html(self, slug, marked=()):
        """Метки областей вуза (includes/_area_chips.html) — на ленте их больше нет, их показывает карточка вуза
        в профиле. marked — выбранные области («Мои области»)."""
        from django.template.loader import render_to_string
        from apps.quiz import services as quiz_services
        card = quiz_services.attach_areas([University.objects.get(slug=slug)], marked=list(marked))[0]
        return render_to_string("includes/_area_chips.html", {"university": card})

    def featured_of(self, interests=None):
        profile = self.profile(interests=interests)
        return featured(self.items(profile), profile)


class FeedTests(PagesTestCase):
    """Вузы (docs/redesign-v5/PROMPT.md, 6.6): фраза-фильтр, фильтр «по вашим областям», город, сортировка, строки."""

    def feed(self, query=""):
        return self.client.get(reverse("feed") + query)

    def sentence(self, response):
        html = response.content.decode()
        start = html.index('<p class="sentence">')
        return re.sub(r"<[^>]+>", "", html[start:html.index("</p>", start)])

    def test_guest_alphabet_without_tabs(self):
        self.program(self.a, self.phys, "Физика", SAFE)
        self.program(self.b, self.econ, "Экономика", SAFE - 10)
        self.program(self.b, self.econ, "Экономика без данных")
        response = self.feed()
        self.assertEqual((response.context["sort"], response.context["sortable"]), ("alpha", False))
        self.assertNotContains(response, 'aria-label="Сортировка"')  # без баллов вкладок нет
        self.assertEqual(self.slugs(response.context["universities"]), ["a", "b"])  # по алфавиту
        self.assertEqual(self.sentence(response), "Вузы в любом городе")  # областей нет — фраза короче
        html = response.content.decode()
        self.assertIn('<p class="pmeta">Москва · 2 программы</p>', html)
        self.assertRegex(html, r"<b>130</b>\s*<span>самый низкий проходной</span>")
        self.assertIn('data-search=" Б университет Москва" data-short="" data-name="Б университет" data-city="Москва"', html)
        for gone in ("uni-card", 'class="card__tags"', 'class="bars"', 'class="like', "Пройдите тест", "featured"):
            self.assertNotIn(gone, html)

    def test_areas_filter_and_toggle(self):
        design_uni = University.objects.create(name="В дизайна", slug="design", city="Москва")
        self.program(design_uni, self.design, "Дизайн", SAFE)
        self.program(self.a, self.phys, "Физика", SAFE)
        self.program(self.a, self.econ, "Экономика", SAFE - 20)
        self.program(self.b, self.econ, "Экономика")
        self.login({"design": ("off", "manual"), "physics": ("on", "manual")})
        mine = self.feed()
        self.assertTrue(mine.context["mine"])
        self.assertEqual(self.slugs(mine.context["universities"]), ["a"])  # только с программами по моим областям
        self.assertEqual(self.sentence(mine), "Вузы в любом городе, где есть программы по вашим областям")
        html = mine.content.decode()
        self.assertIn('<p class="pmeta">Долгопрудный · 2 программы, <b>1</b> в ваших областях</p>', html)
        self.assertRegex(html, r"<b>140</b>\s*<span>самый низкий проходной в ваших областях</span>")  # не 120 экономики
        everything = self.feed("?mine=0")
        self.assertFalse(everything.context["mine"])
        self.assertEqual(set(self.slugs(everything.context["universities"])), {"a", "b", "design"})  # и «не моё» тоже
        self.assertEqual(self.sentence(everything), "Все вузы в любом городе")
        self.assertContains(everything, 'name="mine" value="0" checked')

    def test_city_filter(self):
        self.program(self.a, self.phys, "Физика", SAFE)
        self.program(self.b, self.econ, "Экономика", SAFE)
        moscow = self.feed("?city=Москва")
        self.assertEqual(self.slugs(moscow.context["universities"]), ["b"])
        self.assertEqual(self.sentence(moscow), "Вузы в Москве")
        self.assertContains(moscow, '<option value="Москва" selected>Москва</option>')
        self.assertEqual(self.slugs(self.feed("?city=Атлантида").context["universities"]), ["a", "b"])  # нет в базе — любой

    def test_sort_by_scores_then_lowest_passing(self):
        c = University.objects.create(name="В университет", slug="c", city="Томск")
        self.program(self.a, self.phys, "Физика А1", SAFE)
        self.program(self.a, self.phys, "Физика А2", SAFE)  # 2 программы, где баллов хватает
        self.program(self.b, self.phys, "Физика Б", REAL)   # 1, самый низкий проходной 155
        self.program(c, self.phys, "Физика В", SAFE)        # 1, самый низкий проходной 140
        self.program(c, self.phys, "Физика В мечта", DREAM)
        user = self.login({"physics": ("on", "manual")})
        save_user_exams(user, EXAMS["scores"], 0)
        response = self.feed()
        self.assertEqual((response.context["sort"], response.context["sortable"]), ("score", True))
        self.assertEqual(self.slugs(response.context["universities"]), ["a", "c", "b"])
        self.assertContains(response, '<a href="/feed/?sort=score" aria-current="page">По вашим баллам</a>')
        self.assertContains(response, '<a href="/feed/?sort=alpha">По алфавиту</a>')
        alpha = self.feed("?sort=alpha")
        self.assertEqual(self.slugs(alpha.context["universities"]), ["a", "b", "c"])
        self.assertContains(alpha, '<a href="/feed/?sort=alpha" aria-current="page">По алфавиту</a>')
        self.assertContains(self.feed("?city=Томск&sort=alpha"), 'href="/feed/?city=%D0%A2%D0%BE%D0%BC%D1%81%D0%BA&amp;sort=score"')

    def test_empty_universities_last_and_no_zero_areas_tail(self):
        University.objects.create(name="А пустой", slug="empty", city="Владивосток")  # по алфавиту первый
        self.program(self.a, self.phys, "Физика", SAFE)
        self.program(self.b, self.econ, "Экономика", SAFE)
        user = self.login({"physics": ("on", "manual")})
        save_user_exams(user, EXAMS["scores"], 0)
        for sort in ("score", "alpha"):
            response = self.feed(f"?mine=0&sort={sort}")
            self.assertEqual(self.slugs(response.context["universities"])[-1], "empty", sort)
        html = response.content.decode()
        self.assertIn('<p class="pmeta">Владивосток · 0 программ</p>', html)  # без «, 0 в ваших областях»
        self.assertIn('<p class="pmeta">Москва · 1 программа</p>', html)  # программы есть, но не в ваших областях
        self.assertIn('<p class="pmeta">Долгопрудный · 1 программа, <b>1</b> в ваших областях</p>', html)

    def test_more_button(self):
        for n in range(11):
            uni = University.objects.create(name=f"Вуз {n:02}", slug=f"u{n}", city="Томск")
            self.program(uni, self.phys, "Физика", SAFE)
        html = self.feed().content.decode()
        self.assertIn('<button type="button" class="btn btn--ghost btn--sm" data-more-btn></button>', html)
        self.assertEqual(html.count(" data-extra"), 4)  # 13 вузов: видно 9

    def test_20_no_query_per_program(self):
        """Число запросов ленты не зависит от числа программ и вузов.

        Предел 19 у вошедшего: сессия и пользователь (2); профиль — тест, баллы, области, типы,
        «Мой список», лайки, программы лайкнутых вузов, интересы, предпочтения (9); все программы
        с проходными, предметами и их названиями (4); вузы со счётчиками (1); города для фильтра (1);
        уровни программ и вузов (2: проходные и предметы всех программ). Числа строк вузов (программ в ваших
        областях, самый низкий проходной) считаются из тех же оценённых программ — без запроса на вуз.
        Тест и области страница берёт из профиля, второй раз не читает.
        """
        program = self.program(self.a, self.phys, "Физика", SAFE)
        self.program(self.b, self.econ, "Экономика")
        user = self.login({"physics": ("on", "manual")})
        SavedProgram.objects.create(user=user, program=program)
        Favorite.objects.create(user=user, university=self.b)
        with self.assertNumQueries(19):
            self.client.get(reverse("feed"))

        for n in range(10):
            uni = University.objects.create(name=f"Вуз {n}", slug=f"u{n}", city="Томск")
            for k in range(5):
                self.program(uni, self.design, f"Дизайн {k}", SAFE + k)
        with self.assertNumQueries(19):
            self.client.get(reverse("feed"))


class HomeStartTests(PagesTestCase):
    """Главная (docs/redesign-v5/PROMPT.md, 6.2): заголовок со вспышкой, абзац, области абзацем с отметкой
    сохранённых интересов (у гостя тоже), итог и кнопки; форма уходит в подбор."""

    def setUp(self):
        self.program(self.a, self.phys, "Физика", SAFE)
        self.program(self.a, self.econ, "Экономика 1")
        self.program(self.b, self.econ, "Экономика 2")

    def checked(self, html):
        return re.findall(r'name="areas" value="(\w+)"[^>]*checked', html)

    def test_new_guest_has_hero_areas_and_form(self):
        response = self.client.get(reverse("home"))
        html = response.content.decode()
        self.assertContains(response, '<p class="label">Подбор вузов по баллам и интересам</p>')
        self.assertContains(response, 'class="display" id="home-title">Поймите, кем хотите стать<svg class="flash" data-flash')
        self.assertContains(response, '<p class="comp comp--home lightup">Отметьте, что вам интересно, и введите баллы ЕГЭ. '
                                      '<span class="g">Мы разложим программы на надёжные, реальные и мечту.</span></p>')
        self.assertContains(response, f'method="get" action="{reverse("podbor")}"')
        self.assertContains(response, '<input type="hidden" name="only_areas" value="on">')
        # Области с программами, в порядке базы (физика раньше экономики), цвет типа у каждой, ничего не отмечено
        self.assertEqual([a["code"] for a in response.context["areas"]], ["physics", "economics"])
        self.assertIn('<label class="fill c--investigative"><input type="checkbox" class="visually-hidden" name="areas" '
                      'value="physics" data-type="investigative" data-count="1">Физика и энергетика</label>, ', html)
        self.assertEqual(self.checked(html), [])
        self.assertContains(response, "Нажмите на то, что интересно")
        self.assertContains(response, ">Показать все программы</button>")
        self.assertContains(response, f'href="{reverse("quiz")}" class="btn btn--ghost">Не знаю, пройти тест')
        hero = html[html.index('<h1 class="display"'):html.index("</h1>")]
        self.assertNotIn("data-lit=", hero)  # вспышка заголовка серая: лучей нет
        self.assertNotContains(response, 'class="figures')  # слоя фигур нет
        self.assertNotContains(response, "js/story.js")

    def test_guest_saved_interests_are_marked(self):
        session = self.client.session
        session["recs_interests"] = {"physics": {"state": "on", "source": "manual"}}
        session.save()
        response = self.client.get(reverse("home"))
        self.assertEqual(self.checked(response.content.decode()), ["physics"])  # свой выбор гостя, не пример
        self.assertContains(response, "Выбрано <b>1</b> область · <b>1</b> программа")
        self.assertContains(response, ">Показать 1 программу</button>")
        self.assertContains(response, 'data-lit="investigative"')  # луч типа отмеченной области

    def test_account_interests_are_marked_and_counted(self):
        self.login({"economics": ("on", "manual"), "physics": ("off", "manual")})
        response = self.client.get(reverse("home"))
        self.assertEqual(self.checked(response.content.decode()), ["economics"])  # «не моё» не отмечено
        self.assertEqual((response.context["marked_count"], response.context["marked_programs"]), (1, 2))
        self.assertContains(response, "Выбрано <b>1</b> область · <b>2</b> программы")
        self.assertContains(response, ">Показать 2 программы</button>")
        self.assertContains(response, 'data-lit="conventional"')

    def test_empty_account_starts_without_marks(self):
        self.login()
        response = self.client.get(reverse("home"))
        self.assertEqual(self.checked(response.content.decode()), [])
        self.assertContains(response, ">Показать все программы</button>")

    def test_quiz_result_link_instead_of_quiz(self):
        from apps.quiz.testing import make_quiz_result

        user = self.login()
        make_quiz_result(user, ["investigative"], ["physics"])
        response = self.client.get(reverse("home"))
        self.assertTrue(response.context["has_quiz"])
        self.assertContains(response, f'href="{reverse("quiz_result")}" class="btn btn--ghost">Мой результат')
        self.assertNotContains(response, "Не знаю, пройти тест")

    def test_form_targets_work_in_podbor(self):
        """Форма главной: несколько областей из адреса — временный фильтр; без областей — все программы."""
        self.login({"physics": ("on", "manual")})
        podbor = self.client.get(reverse("podbor") + "?areas=physics&areas=economics&only_areas=on")
        self.assertEqual(podbor.context["selected_areas"], ["physics", "economics"])
        everything = self.client.get(reverse("podbor") + "?only_areas=on")
        self.assertEqual(everything.context["selected_areas"], [])  # не сохранённая физика, а все области
        self.assertEqual(self.client.get(reverse("podbor")).context["selected_areas"], ["physics"])  # интересы целы

    def test_guide_is_public_and_keeps_original_steps_and_scripts(self):
        response = self.client.get(reverse("guide"))
        self.assertTemplateUsed(response, "guide.html")
        for step in ("points", "interests", "list", "unis", "saved"):
            self.assertContains(response, f'id="step-{step}"')
        self.assertNotContains(response, "js/story.js")  # маршрута на фоне больше нет
        self.assertNotContains(response, "js/pick-light.js")  # света от точки больше нет
        self.assertContains(response, 'href="/guide/" aria-current="page">Как это работает')  # ссылка в подвале

    def test_home_query_count_does_not_grow_with_catalog(self):
        from django.db import connection
        from django.test.utils import CaptureQueriesContext

        with CaptureQueriesContext(connection) as initial:
            self.client.get(reverse("home"))
        for n in range(12):
            self.program(self.a, self.phys, f"Физика {n}", SAFE)
        with CaptureQueriesContext(connection) as populated:
            self.client.get(reverse("home"))
        self.assertEqual(len(initial), len(populated))


class GuideTests(PagesTestCase):
    def test_no_summary_without_exams(self):
        self.program(self.a, self.phys, "Физика", SAFE)
        context = self.client.get(reverse("guide")).context
        self.assertIsNone(context["summary"])
        self.assertFalse(context["has_exams"])

    def test_summary_counts_and_top_from_different_universities(self):
        self.program(self.a, self.phys, "Физика А", SAFE)
        self.program(self.a, self.econ, "Экономика А", SAFE)
        self.program(self.b, self.phys, "Физика Б", SAFE)
        user = self.login({"physics": ("on", "manual")})
        save_user_exams(user, EXAMS["scores"], EXAMS.get("bonus", 0))
        context_response = self.client.get(reverse("guide"))
        context = context_response.context
        summary = context["summary"]
        self.assertIsNotNone(summary)
        self.assertGreaterEqual(summary["counts"]["total"], 1)
        self.assertEqual(summary["counts"]["total"], sum(summary["counts"][g] for g in ("safe", "real", "dream")))
        universities = [i["university"].id for i in summary["top"]]
        self.assertEqual(len(universities), len(set(universities)))  # три лучших — из разных вузов
        self.assertLessEqual(len(summary["top"]), 3)
        # Программа ведёт на свою строку во вкладке «Программы», а не просто на страницу вуза
        html = context_response.content.decode()
        for item in summary["top"]:
            self.assertIn(f'{reverse("university_detail", args=[item["university"].slug])}#program-{item["program"].id}', html)

    def test_type_tiles_count_programs_and_link_to_podbor(self):
        for n in range(3):
            self.program(self.a, self.econ, f"Экономика {n}")
        self.program(self.a, self.phys, "Физика")
        tiles = {t["code"]: t for t in self.client.get(reverse("guide")).context["type_tiles"]}
        self.assertEqual(set(tiles), {"conventional", "investigative"})  # только типы, у которых есть программы
        self.assertEqual(tiles["conventional"]["programs_count"], 3)
        self.assertEqual(tiles["investigative"]["programs_count"], 1)
        self.assertIn("areas=economics", tiles["conventional"]["url"])
        self.assertIn("only_areas=on", tiles["conventional"]["url"])
        self.assertNotIn("svg", tiles["conventional"])  # фигур у типов больше нет

    def test_stats(self):
        self.program(self.a, self.phys, "Физика")
        self.program(self.b, self.econ, "Экономика")
        stats = self.client.get(reverse("guide")).context["stats"]
        self.assertEqual((stats["programs"], stats["universities"], stats["areas"]), (2, University.objects.count(), 2))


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

    def test_guide_tiles_marked_from_lead_types(self):
        for direction, name in [(self.phys, "Физика"), (self.cs, "IT"), (self.econ, "Экономика"),
                                (self.design, "Дизайн")]:
            self.program(self.a, direction, name, SAFE)
        law = Direction.objects.create(code="40.03.01", name="Юриспруденция")
        self.program(self.b, law, "Право")
        self.program(self.b, self.design, "Дизайн Б")
        self.login(self.FIVE)

        home = self.client.get(reverse("guide"))
        marked = {t["code"]: t["marked"] for t in home.context["type_tiles"]}
        # Плитка «ваш тип» — у четырёх типов выбранных областей; дизайн (творец) не выбран
        self.assertEqual(marked, {"investigative": True, "realistic": True, "conventional": True,
                                  "enterprising": True, "artistic": False})
        html = home.content.decode()
        self.assertEqual(html.count("выбран вами"), 4)
        self.assertEqual(html.count("guide-type c--"), 5)

    def test_tags_all_checked_areas_any_number_of_types(self):
        """Метки вузов — все отмеченные области, без ограничения «не больше трёх типов»."""
        law = Direction.objects.create(code="40.03.01", name="Юриспруденция")
        # В карточке до трёх областей: раскладываем по двум вузам
        self.program(self.a, self.phys, "Физика", SAFE)
        self.program(self.a, self.cs, "IT", SAFE)
        self.program(self.a, self.design, "Дизайн")
        self.program(self.b, self.econ, "Экономика", SAFE)
        self.program(self.b, law, "Право", SAFE)
        marked = [code for code, (state, _) in self.FIVE.items() if state == "on"]  # дизайн — «не моё»
        chips = markup.chips(self.chips_html("a", marked)) + markup.chips(self.chips_html("b", marked))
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
        chips = {name: (cls, chosen, hidden) for cls, chosen, hidden, name in markup.chips(self.chips_html("a", ["math"]))}
        self.assertEqual(chips["Математика и анализ данных"], (" c--conventional", True, True))
        self.assertEqual(chips["Экономика и финансы"], (" c--conventional", False, False))

    def test_guest_without_interests_tiles_without_mark(self):
        self.program(self.a, self.phys, "Физика", SAFE)
        home = self.client.get(reverse("guide"))
        html = home.content.decode()
        self.assertTrue(home.context["type_tiles"])
        # Выбранных нет — ни одной плитки с отметкой «ваш тип», а цвет типа у всех
        self.assertEqual({t["marked"] for t in home.context["type_tiles"]}, {False})
        self.assertNotIn("выбран вами", html)
        self.assertNotIn("is-chosen", html)


class ScreenColorsTests(PagesTestCase):
    """Витрина и полосы — из того же набора ведущих типов (план, 16). Полосы остались в профиле (на ленте их нет),
    слоя фигур нет ни на одной странице (редизайн v5, раздел 5)."""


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
        self.assertEqual(self.lead_types(), [])
        self.assertEqual(self.bars(feed.content.decode()), {})  # на ленте полос больше нет
        profile = self.client.get(reverse("profile")).content.decode()
        bars = self.bars(profile)
        self.assertEqual(len(bars), 6)
        self.assertEqual(set(bars.values()), {False})  # главных нет — все яркие
        self.assertNotIn("bar--dim", profile)

    def test_manual_interests_without_quiz_keep_quiz_link(self):
        self.program(self.a, self.phys, "Физика", SAFE)
        self.login({"physics": ("on", "manual")})
        response = self.client.get(reverse("guide"))
        self.assertNotIn("figure_areas", response.context)  # фигур больше нет
        self.assertFalse(response.context["has_quiz"])
        self.assertContains(response, "Пройти тест")  # но тест всё ещё предлагается

    def test_featured_even_when_area_not_marked(self):
        self.program(self.b, self.econ, "Экономика", SAFE)  # витрина — экономика (организатор), отмечена физика
        self.login({"physics": ("on", "manual")})
        best = self.featured_of({"physics": ("on", "manual")})
        self.assertEqual(best["program"].name, "Экономика")
        self.assertEqual(best["type_code"], "conventional")
        self.assertNotContains(self.client.get(reverse("feed")), "uni-card--featured")  # выделенной карточки нет

    def test_bars_all_lead_types_and_figures_three_types_max(self):
        from apps.quiz.testing import make_quiz_result

        for direction, name in [(self.phys, "Физика"), (self.cs, "IT"), (self.econ, "Экономика"),
                                (self.design, "Дизайн")]:
            self.program(self.a, direction, name, SAFE)
        user = self.login(LeadTypesTests.FIVE)
        make_quiz_result(user, ["artistic"], ["design", "media", "philology"])  # тест — творец, а ведущие — из интересов
        profile = self.client.get(reverse("profile")).content.decode()
        self.assertEqual(self.bars(profile), {
            "investigative": False, "realistic": False, "conventional": False, "enterprising": False,
            "artistic": True, "social": True})  # все шесть цветные; творец не ведущий — приглушён
        for url in [reverse("home"), reverse("guide"), reverse("feed"), reverse("profile")]:
            html = self.client.get(url).content.decode()
            with self.subTest(url=url):
                self.assertNotIn('class="figures', html)  # слоя фигур нет
                self.assertNotIn('class="fig ', html)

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
        self.assertEqual(self.lead_types(),
                         ["realistic", "investigative", "conventional", "enterprising", "artistic"])
        bars = self.bars(html)
        self.assertEqual(bars, {})  # на ленте полос больше нет
        self.assertEqual(self.lead_title(), "Практик, исследователь, организатор, предприниматель и творец")
        self.assertNotIn('class="fig ', html)  # фигур нет

        profile = self.client.get(reverse("profile")).content.decode()
        bars = self.bars(profile)
        self.assertEqual({t for t, dim in bars.items() if not dim},
                         {"realistic", "investigative", "conventional", "enterprising", "artistic"})
        self.assertEqual(bars["social"], True)  # социальный: областей не отмечено — приглушён, но цветной
        self.assertEqual(len(bars), 6)

    def test_high_test_percent_without_checked_area_bar_dimmed(self):
        from apps.quiz.testing import make_quiz_result

        user = self.login({"it": ("on", "manual")})
        make_quiz_result(user, ["social"], ["psychology"], scores={**self.SCORES, "social": 95})
        self.assertEqual(self.lead_types(), ["realistic"])
        self.assertEqual(self.lead_title(), "Практик")
        bars = self.bars(self.client.get(reverse("profile")).content.decode())
        self.assertEqual(bars["social"], True)  # 95 %, но областей не отмечено: приглушён
        self.assertEqual(bars["realistic"], False)

    def test_feed_lead_names_without_comment_text(self):
        from apps.quiz.testing import make_quiz_result

        self.program(self.a, self.cs, "IT", SAFE)
        user = self.login({"it": ("on", "manual")})
        make_quiz_result(user, ["realistic"], ["it"])
        response = self.client.get(reverse("feed"))
        self.assertEqual(self.lead_title(), "Практик")
        self.assertNotContains(response, "cycle сдвигается")  # комментарий шаблона не вылез на страницу
        self.assertNotContains(response, "{#")

    def test_featured_when_area_checked(self):
        self.program(self.b, self.econ, "Экономика", SAFE)
        self.login({"economics": ("on", "manual")})
        self.assertEqual(self.featured_of({"economics": ("on", "manual")})["type_code"], "conventional")
        self.assertNotContains(self.client.get(reverse("feed")), "uni-card--featured")

    def test_guest_without_interests_featured(self):
        self.program(self.a, self.phys, "Физика", SAFE)
        feed = self.client.get(reverse("feed"))
        self.assertEqual(self.featured_of()["type_code"], "investigative")  # тип есть у всех
        self.assertNotIn("figure_areas", feed.context)  # фигур больше нет


class FeaturedTileTests(PagesTestCase):
    """Витрина (лучшая программа с проходным, apps.recs.scoring.featured) — функция осталась, а выделенной карточки
    на ленте и плитки «Проходной» на странице вуза больше нет (редизайн v5, разделы 5 и 6.6)."""

    def add_year(self, program, score, year=2024):
        from apps.scores.models import PassingScore
        PassingScore.objects.create(
            program=program, year=year, place_type="budget", score=score,
            source_url="https://example.com", checked_at=program.scores.first().checked_at,
        )

    def pages(self, slug="b"):
        return (
            self.client.get(reverse("feed")),
            self.client.get(reverse("university_detail", args=[slug])),
        )

    def assert_no_tiles(self, feed, detail):
        self.assertNotContains(feed, "uni-card--featured")
        self.assertNotContains(detail, "uni-key")

    def test_featured_with_marked_area(self):
        econ = self.program(self.b, self.econ, "Экономика", SAFE)
        self.add_year(econ, SAFE - 5)
        self.login({"economics": ("on", "manual")})
        feed, detail = self.pages()
        best = self.featured_of({"economics": ("on", "manual")})
        self.assertEqual(best["program"].name, "Экономика")
        self.assertEqual(best["type_code"], "conventional")
        self.assert_no_tiles(feed, detail)

    def test_marked_area_preferred_over_better_unmarked(self):
        self.program(self.a, self.phys, "Физика", SAFE)
        self.program(self.b, self.econ, "Экономика", SAFE)
        profile = self.profile(interests={"physics": ("on", "manual")})
        items = self.items(profile)
        items.sort(key=lambda i: i["program"].name != "Экономика")  # неотмеченная первой
        self.assertEqual(featured(items)["program"].name, "Экономика")
        self.assertEqual(featured(items, profile)["program"].name, "Физика")

    def test_featured_when_area_not_marked(self):
        econ = self.program(self.b, self.econ, "Экономика", SAFE)
        self.add_year(econ, SAFE - 5)
        self.login({"physics": ("on", "manual")})  # отмечена физика, у неё проходных нет: берём лучшую вообще
        feed, detail = self.pages()
        self.assertEqual(self.featured_of({"physics": ("on", "manual")})["program"].name, "Экономика")
        self.assert_no_tiles(feed, detail)

    def test_guest_featured(self):
        self.program(self.b, self.econ, "Экономика", SAFE)
        feed, detail = self.pages()
        self.assertEqual(self.featured_of()["type_code"], "conventional")
        self.assert_no_tiles(feed, detail)

    def test_no_passing_no_featured(self):
        self.program(self.b, self.econ, "Экономика")
        self.login({"economics": ("on", "manual")})
        feed, detail = self.pages()
        self.assertIsNone(self.featured_of({"economics": ("on", "manual")}))
        self.assertNotIn("featured", feed.context)
        self.assertNotIn("featured", detail.context)

    def test_one_year_featured_without_chart(self):
        self.program(self.b, self.econ, "Экономика", SAFE)
        self.login({"economics": ("on", "manual")})
        feed, detail = self.pages()
        best = self.featured_of({"economics": ("on", "manual")})
        self.assertEqual(best["chart"]["latest"]["score"], SAFE)
        self.assertFalse(best["chart"]["has_chart"])
        self.assertNotContains(feed, "chart--mini")
        self.assertNotContains(detail, "chart--mini")

    def test_no_chart_does_not_swap_program(self):
        # У отмеченной экономики один год, у неотмеченной физики два: берём экономику, график не нужен
        self.program(self.b, self.econ, "Экономика", SAFE)
        phys = self.program(self.b, self.phys, "Физика", SAFE)
        self.add_year(phys, SAFE - 5)
        self.login({"economics": ("on", "manual")})
        best = self.featured_of({"economics": ("on", "manual")})
        self.assertEqual(best["program"].name, "Экономика")
        self.assertFalse(best["chart"]["has_chart"])


class UniversityAreasTests(PagesTestCase):
    """Области вуза: порядок (выбранные первыми), чипы карточек (3 и «ещё N областей»), строки программ на странице
    вуза (плитки «Области» больше нет). Цвет типа у всех, отметка и скрытый текст «выбрана вами» — только у выбранных."""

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

    def test_card_chips_three_colored_chosen_have_mark_and_hidden_text(self):
        self.big()
        html = self.chips_html("big", ["philology"])
        self.assertEqual(markup.chips(html), [
            (" c--artistic", True, True, "Лингвистика и филология"),  # выбранная: подложка (is-chosen) и скрытый текст
            (" c--social", False, False, "История и политология"),     # остальные: цветная точка, без подложки
            (" c--artistic", False, False, "Дизайн и искусство"),
        ])
        self.assertIn('<p class="more-note">ещё 4 области</p>', html)  # 7 областей, 3 чипа

    def test_card_chips_guest_all_colored_none_chosen(self):
        self.big()
        html = self.chips_html("big")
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
        self.assertNotIn("more-note", self.chips_html("a"))

    def test_university_rows_colored_chosen_only_marked(self):
        self.big()
        self.login({"philology": ("on", "manual")})
        response = self.client.get(reverse("university_detail", args=["big"]))
        html = response.content.decode()
        self.assertNotIn("uni-areas", html)  # плитки «Области» нет
        self.assertNotIn("university_areas", response.context)
        rows = markup.program_rows(html)
        chosen = [(cls, hidden, name) for cls, is_chosen, hidden, name in rows if is_chosen]
        self.assertEqual(chosen, [(" c--artistic", True, "45.03.01 №0")])  # только программа филологии
        self.assertTrue(all(cls.startswith(" c--") for cls, *_ in rows))  # цвет типа у всех строк

    def test_university_rows_guest_colored_none_chosen(self):
        self.big()
        rows = markup.program_rows(self.client.get(reverse("university_detail", args=["big"])).content.decode())
        self.assertEqual(len(rows), sum(self.BIG.values()))
        self.assertFalse(any(is_chosen or hidden for _, is_chosen, hidden, _ in rows))
        self.assertTrue(all(cls.startswith(" c--") for cls, *_ in rows))

    def test_one_area(self):
        self.program(self.a, self.phys, "Физика")
        response = self.client.get(reverse("university_detail", args=["a"]))
        self.assertNotIn("university_areas", response.context)
        self.assertNotIn("more-note", response.content.decode())
        self.assertEqual(markup.chips(self.chips_html("a")), [(" c--investigative", False, False, "Физика и энергетика")])

    def test_no_areas(self):
        response = self.client.get(reverse("university_detail", args=["a"]))
        self.assertNotContains(response, "Области пока не указаны.")  # плитки «Области» нет
        self.assertNotIn("card__tags", self.chips_html("a"))

    def test_podbor_colored_for_all_without_chosen_mark(self):
        # Экономика в подборе через временный фильтр ?areas= — показывается, не выбрана: цветная, без подложки
        self.program(self.a, self.phys, "Физика", SAFE)
        self.program(self.b, self.econ, "Экономика", SAFE)
        url = reverse("podbor") + "?areas=physics&areas=economics"
        session = self.client.session
        session["recs_interests"] = {"physics": {"state": "on", "source": "manual"}}
        session.save()
        # Строки программ (components/_program_line.html): область короткая и залита цветом своего типа у всех —
        # и без баллов (группа «Без оценки»), и с баллами; «выбрано вами» в подборе не помечается
        line = r'<p class="pname"><a [^>]*>([^<]*)</a></p>\s*<p class="pmeta">.*?<span class="a fill is-on c--(\w+)">([^<]*)</span>'
        for exams in (None, EXAMS):
            if exams:
                session["exam_scores"] = exams
                session.save()
            html = self.client.get(url).content.decode()
            rows = {name: (code, short) for name, code, short in re.findall(line, html)}
            self.assertEqual(rows, {"Физика": ("investigative", "Физика"), "Экономика": ("conventional", "Экономика")})
            self.assertNotIn("выбрана вами", html)


class WordingTests(PagesTestCase):
    """Два понятия не смешиваем: «области» (фильтр, чипы, плитки) и «типы интересов» (тест, полосы)."""

    def test_podbor_filter_texts(self):
        self.program(self.a, self.phys, "Физика", SAFE)
        self.login({"physics": ("on", "manual")})
        html = self.client.get(reverse("podbor")).content.decode()
        self.assertIn('<legend class="podbor-panel__title">Области</legend>', html)
        self.assertIn('Программы по <button type="button" aria-expanded="false" aria-controls="panel-areas" '
                      'data-sentence-toggle><span data-live="s-areas">физике</span></button>', html)  # дательный падеж
        self.assertNotIn("Интересы</legend>", html)
        self.assertNotIn("Отметьте, что интересно", html)

    def test_feed_without_types_card(self):
        """Карточки «Ваши типы интересов» на ленте больше нет; «интересы» и «типы» по-прежнему не смешиваются."""
        from apps.quiz.testing import make_quiz_result
        self.program(self.a, self.cs, "IT", SAFE)
        user = self.login({"it": ("on", "manual")})
        make_quiz_result(user, ["realistic"], ["it"])
        html = self.client.get(reverse("feed")).content.decode()
        self.assertNotIn("Ваши типы интересов", html)
        self.assertNotIn("Ваши интересы", html)

    def test_guide_texts(self):
        html = self.client.get(reverse("guide")).content.decode()
        self.assertIn('id="step-interests-title">Выберите интересующие направления', html)
        self.assertNotIn('Мои области', html)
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
        # JS-копии: те же формы и те же условия (проверить числа без запуска JS нельзя, поэтому сверяем правила)
        js = pathlib.Path("static/js/live-podbor.js").read_text()
        self.assertEqual(js.count("const plural = "), 1)
        for rule in ("n10 === 1 && n100 !== 11", "n10 >= 2 && n10 <= 4 && (n100 < 12 || n100 > 14)",
                     "plural(total, 'программа', 'программы', 'программ')"):
            self.assertIn(rule, js)
        home = pathlib.Path("static/js/home.js").read_text()  # главная: области и программы
        for rule in ("n10 === 1 && n100 !== 11", "n10 >= 2 && n10 <= 4 && (n100 < 12 || n100 > 14)",
                     "plural(programs, 'программа', 'программы', 'программ')",
                     "plural(programs, 'программу', 'программы', 'программ')",
                     "plural(checked.length, 'область', 'области', 'областей')"):
            self.assertIn(rule, home)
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


class HeaderFooterTests(PagesTestCase):
    """Шапка и подвал (docs/redesign-v5/PROMPT.md, 6.1)."""

    def test_header_links_search_and_login(self):
        html = self.client.get(reverse("podbor")).content.decode()
        header = html[html.index('<header class="site-header">'):html.index("</header>")]
        self.assertIn(f'href="{reverse("podbor")}" class="site-header__link" aria-current="page">Подбор', header)
        self.assertIn(">Вузы</a>", header)
        self.assertIn(">Тест</a>", header)
        self.assertNotIn(reverse("guide"), header)  # «Как пользоваться» — в подвале
        self.assertIn(f'method="get" action="{reverse("feed")}"', header)  # поиск ищет вузы
        self.assertIn('placeholder="Найти вуз"', header)
        self.assertIn("data-theme-toggle", header)
        self.assertIn(f'href="{reverse("login")}" class="btn btn--text btn--sm site-header__wide">Войти', header)
        self.login()
        header = self.client.get(reverse("podbor")).content.decode()
        self.assertIn(f'href="{reverse("profile")}" class="btn btn--text btn--sm site-header__wide">Профиль', header)

    def test_feed_search_keeps_query(self):
        response = self.client.get(reverse("feed") + "?q=МГУ")
        self.assertContains(response, 'id="site-search-q" name="q" placeholder="Найти вуз" autocomplete="off" spellcheck="false" value="МГУ"')

    def test_footer_links_source_and_wordmark(self):
        html = self.client.get(reverse("home")).content.decode()
        footer = html[html.index('<footer class="site-footer">'):html.index("</footer>")]
        for name in ("guide", "about", "privacy", "terms", "podbor", "feed", "quiz"):
            self.assertIn(f'href="{reverse(name)}"', footer)
        self.assertIn(">Как это работает</a>", footer)
        self.assertIn("Проходные баллы с сайтов вузов, приём ", footer)
        self.assertIn('class="wordmark site-footer__mark">Вузорение', footer)
        # Вспышка: все шесть лучей по очереди при появлении
        self.assertIn('data-lit="realistic investigative artistic social enterprising conventional"', footer)
        self.assertIn('data-play="view"', footer)


class PodborPaperTests(PagesTestCase):
    """Подбор на бумаге (docs/redesign-v5/PROMPT.md, 6.5): фраза-фильтр, вкладки групп, строки программ."""

    def page(self, query=""):
        return self.client.get(reverse("podbor") + query)

    def guest_exams(self):
        session = self.client.session
        session["exam_scores"] = EXAMS
        session.save()

    def test_initials_not_torn_from_surname(self):
        """«им. Н. Э. Баумана» переносится только целиком: неразрывные пробелы после «им.»/«имени» и инициалов —
        в коротком и полном имени на странице вуза, в ленте и в строке программы. В атрибутах поиска — обычные."""
        from apps.catalog.labels import glue_initials

        nb = " "
        self.assertEqual(glue_initials("МГТУ им. Н. Э. Баумана"), f"МГТУ им.{nb}Н.{nb}Э.{nb}Баумана")
        self.assertEqual(glue_initials("университет имени М. В. Ломоносова"), f"университет имени{nb}М.{nb}В.{nb}Ломоносова")
        self.assertEqual(glue_initials("МГУ им. Ломоносова"), f"МГУ им.{nb}Ломоносова")
        self.assertEqual(glue_initials("НИУ ВШЭ"), "НИУ ВШЭ")
        uni = University.objects.create(name="Университет имени Н. Э. Баумана", short_name="МГТУ им. Н. Э. Баумана",
                                        slug="bm", city="Москва")
        self.program(uni, self.phys, "Физика", SAFE)
        short, full = f"МГТУ им.{nb}Н.{nb}Э.{nb}Баумана", f"Университет имени{nb}Н.{nb}Э.{nb}Баумана"
        page = self.client.get(reverse("university_detail", args=["bm"])).content.decode()
        self.assertIn(f'id="uni-title">{short}</h1>', page)
        self.assertIn(f'<p class="uni-fullname">{full}</p>', page)
        feed = self.client.get(reverse("feed")).content.decode()
        self.assertIn(f">{short}</a><small>{full}</small>", feed)
        self.assertIn('data-short="МГТУ им. Н. Э. Баумана"', feed)
        self.guest_exams()
        self.assertIn(f"<b>{short}</b>", self.page("?all=1").content.decode())

    def test_uni_summary_numbers_in_words(self):
        """Абзац под названием вуза (PROMPT 6.7): числа до десяти словами, падеж после «по», «Обе/Все/Она»."""
        from apps.catalog.labels import uni_summary

        def text(*args):
            s = uni_summary(*args)
            return " ".join(filter(None, [s["lead"], s["rest"]])), s["ask_exams"]
        self.assertEqual(text(40, 2, 2, True, True), ("40 программ. Две из них в ваших областях, по обеим ваших баллов хватает.", False))
        self.assertEqual(text(40, 5, 3, True, True), ("40 программ. Пять из них в ваших областях, по трём из них ваших баллов хватает.", False))
        self.assertEqual(text(40, 3, 0, True, True), ("40 программ. Три из них в ваших областях, по ним пока не хватает баллов.", False))
        self.assertEqual(text(7, 7, 7, True, True), ("Семь программ. Все в ваших областях, по всем ваших баллов хватает.", False))
        self.assertEqual(text(21, 11, 1, True, True), ("21 программа. 11 из них в ваших областях, по одной из них ваших баллов хватает.", False))
        self.assertEqual(text(40, 2, 0, True, False), ("40 программ. Две из них в ваших областях.", True))  # + «Введите баллы…»
        self.assertEqual(text(40, 2, 2, False, True), ("40 программ.", False))  # областей нет — только число
        self.assertEqual(text(0, 0, 0, True, True), ("Программ пока нет.", False))

    def test_labels(self):
        from apps.catalog import labels

        self.assertEqual(labels.areas_dative([]), "всем областям")
        self.assertEqual(labels.areas_dative(["medicine", "psychology"]), "медицине и психологии")
        self.assertEqual(labels.areas_dative(["it", "math", "law"]), "программированию, математике и праву")
        self.assertEqual(labels.areas_dative(["it", "math", "law", "media", "design"]), "5 областям")
        self.assertEqual(labels.areas_dative(["x"] * 21), "21 области")
        self.assertEqual(labels.city_in("Казань"), "Казани")
        self.assertEqual(labels.city_in("Ростов-на-Дону"), "Ростове-на-Дону")
        self.assertEqual(labels.city_in("Сочи"), "городе Сочи")  # формы нет в словаре
        self.assertEqual(labels.city_in(""), "любом городе")
        self.assertEqual(labels.area_short("biology", "Биология и экология"), "Биология")
        self.assertEqual(labels.area_short("new", "Новая область"), "Новая область")
        from apps.catalog.models import University
        for city in University.objects.values_list("city", flat=True).distinct():
            self.assertIn(city, labels.CITY_IN)  # у городов из базы форма есть

    def test_best_three_sum(self):
        from apps.podbor.services import best_three_sum

        self.assertIsNone(best_three_sum({"scores": {}}))
        self.assertEqual(best_three_sum({"scores": {"russian": 96, "biology": 98, "chemistry": 92, "math": 74},
                                         "bonus": 5}), 286)  # без достижений и без четвёртого предмета
        self.assertEqual(best_three_sum({"scores": {"russian": 80, "math": 70}}), 150)

    def sentence(self, html):
        return re.sub(r"<[^>]+>", "", html[html.index('<p class="sentence">'):html.index("</p>", html.index('<p class="sentence">'))])

    def test_sentence_states(self):
        self.program(self.a, self.phys, "Физика", SAFE)
        self.program(self.b, self.econ, "Экономика", SAFE)
        self.program(self.b, self.design, "Дизайн", SAFE)
        self.assertEqual(self.sentence(self.page().content.decode()),
                         "Программы по всем областям в любом городе для суммы введите баллы")
        self.guest_exams()
        two = self.page("?areas=physics&areas=economics&only_areas=on&city=Москва").content.decode()
        self.assertEqual(self.sentence(two), "Программы по физике и экономике в Москве для суммы 160")
        self.program(self.a, self.cs, "Информатика", SAFE)
        many = "&".join(f"areas={c}" for c in ("physics", "economics", "design", "it"))
        self.assertEqual(self.sentence(self.page(f"?{many}&only_areas=on&city=Долгопрудный").content.decode()),
                         "Программы по 4 областям в Долгопрудном для суммы 160")  # больше трёх — числом

    def test_areas_cloud_like_home(self):
        self.program(self.a, self.phys, "Физика", SAFE)
        self.program(self.b, self.econ, "Экономика", SAFE)
        response = self.page("?areas=economics&only_areas=on")
        self.assertEqual([a["code"] for a in response.context["area_choices"]], ["physics", "economics"])  # порядок базы
        self.assertContains(response, '<label class="fill c--conventional"><input type="checkbox" class="visually-hidden" '
                                      'name="areas" value="economics" checked>Экономика и финансы</label>')
        self.assertContains(response, 'aria-controls="panel-areas"')
        self.assertContains(response, 'id="panel-more" data-sentence-panel')  # «Ещё условия»: места, цена, вузы
        for field in ('name="place"', 'name="max_fee"', "data-unis-open", 'name="city"'):
            self.assertContains(response, field)
        self.assertContains(response, "js/sentence.js")

    def test_tabs_only_non_empty_groups_with_hints(self):
        from apps.podbor.services import GROUPS

        self.program(self.a, self.phys, "Физика надёжно", SAFE)
        self.program(self.a, self.econ, "Экономика мечта", DREAM)
        self.program(self.b, self.design, "Дизайн без данных")
        self.guest_exams()
        html = self.page("?all=1").content.decode()
        tabs = html[html.index('data-tabs="local"'):html.index("</nav>", html.index('data-tabs="local"'))]
        self.assertEqual(re.findall(r'href="#(\w+)">([^<]+) <span>(\d+)</span>', tabs),
                         [("safe", "Надёжно", "1"), ("dream", "Мечта", "1"), ("unknown", "Без оценки", "1")])
        hints = dict((code, hint) for code, _, hint in GROUPS)
        self.assertIn(f'<p class="tabnote">{hints["safe"]}</p>', html)
        self.assertIn(f'<p class="tabnote">{hints["dream"]}</p>', html)
        self.assertNotIn('id="real"', html)  # пустой группы нет совсем

    def test_program_lines(self):
        safe = self.program(self.a, self.phys, "Физика надёжно", SAFE)
        self.program(self.a, self.econ, "Экономика мечта", DREAM)
        dvi = self.program(self.b, self.design, "Дизайн с ДВИ", 190)  # ЕГЭ 160 → за ДВИ нужно 30
        ProgramSubject.objects.create(program=dvi, subject=self.subjects["creative"])
        self.program(self.b, self.econ, "Экономика без данных")
        self.guest_exams()
        html = self.page("?all=1").content.decode()
        self.assertIn(f'<a href="/university/a/#program-{safe.id}">Физика надёжно</a>', html)
        self.assertIn('<b>А университет</b> · бакалавриат · <span class="a fill is-on c--investigative">Физика</span>', html)
        self.assertRegex(html, r"<b>140</b>\s*<span>проходной 2025 · <em>запас \+20</em></span>")
        self.assertRegex(html, r"<b>170</b>\s*<span>проходной 2025 · <em>не хватает 10</em></span>")
        self.assertRegex(html, r"<b>190</b>\s*<span>проходной 2025 · <em>нужно за ДВИ от 30</em></span>")
        self.assertRegex(html, r'(?s)Экономика без данных</a>.*?<span class="pscore">\s*<span>нет данных</span>')
        self.assertIn('class="save" title="Войдите, чтобы сохранить">В список</a>', html)  # гость — ссылка на вход
        self.assertNotIn("Как посчитали", html)
        self.assertNotIn("program-card", html)

    def test_found_count_equals_tabs(self):
        """«Найдено N» = сумма вкладок: программы «не хватает много» и «не подходят предметы» во вкладках не видны
        и не считаются — ни при загрузке, ни в ответе живого обновления (тот же HTML, что берёт live-podbor.js)."""
        self.program(self.a, self.phys, "Физика надёжно", SAFE)
        self.program(self.a, self.econ, "Экономика мечта", DREAM)
        self.program(self.b, self.design, "Дизайн без данных")
        self.program(self.b, self.econ, "Экономика далеко", LOW)  # не хватает много
        unfit = self.program(self.b, self.phys, "Физика с физикой", SAFE)
        ProgramSubject.objects.create(program=unfit, subject=self.subjects["physics"])  # физики в баллах нет
        user = self.login()
        save_user_exams(user, EXAMS["scores"], 0)

        def check(response):
            html = response.content.decode()
            tabs = html[html.index('data-tabs="local"'):html.index("</nav>", html.index('data-tabs="local"'))]
            in_tabs = sum(int(n) for n in re.findall(r"<span>(\d+)</span>", tabs))
            self.assertEqual(response.context["result"]["shown"], in_tabs)
            self.assertIn(f'data-live="results" data-total="{in_tabs}"', html)
            return in_tabs

        self.assertEqual(check(self.page("?all=1")), 3)  # надёжно, мечта, без оценки
        self.assertGreater(self.page("?all=1").context["result"]["total"], 3)  # всего после фильтров больше
        response = self.client.post(reverse("interests_save"), {"only_areas": "on", "city": "", "place": "any",
                                                                "max_fee": ""}, follow=True)
        self.assertEqual(check(response), 3)

    def test_more_button_style(self):
        for n in range(11):
            self.program(self.a, self.phys, f"Физика {n}", SAFE)
        self.guest_exams()
        html = self.page("?all=1").content.decode()
        self.assertIn('<button type="button" class="btn btn--ghost btn--sm" data-more-btn></button>', html)
        self.assertEqual(html.count("data-extra"), 2)  # видно 9 строк, остальные — «Показать ещё»


class TabsMarkupTests(PagesTestCase):
    def test_university_tabs_five_links_no_scroll_container_hint(self):
        self.program(self.a, self.phys, "Физика")
        html = self.client.get(reverse("university_detail", args=["a"])).content.decode()
        nav = html[html.index('<nav class="tabs uni-tabs"'):]
        nav = nav[:nav.index("</nav>")]
        self.assertGreaterEqual(len(re.findall(r"<a href=\"#", nav)), 3)
        # «Программы» первая (PROMPT 6.7): без хеша tabs.js открывает первую вкладку
        self.assertEqual(re.findall(r'<a href="#(\w+)"', nav), ["programs", "about", "news", "reviews"])
        self.assertIn('aria-label="Разделы страницы"', nav)
