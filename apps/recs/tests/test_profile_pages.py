"""Страница вуза и профиль на профиле интересов (этап 6). Номера сценариев — из плана, 12.1."""
from datetime import date

from django.urls import reverse

from apps.accounts.models import Favorite, User
from apps.catalog.models import Direction, Faculty, Program
from apps.podbor import services as podbor_services
from apps.podbor.models import SavedProgram
from apps.recs.store import UserStore
from apps.scores.models import PassingScore, ProgramSubject

from .test_scoring import DREAM, EXAMS, LOW, REAL, SAFE, ScoringTestCase


class ProfilePagesTestCase(ScoringTestCase):
    def login(self, interests=None, exams=None, saved=(), liked=()):
        user = User.objects.create_user(email="u@example.com", password="pass12345!")
        for code, (state, source) in (interests or {}).items():
            UserStore(user).set(code, state, source)
        if exams:
            podbor_services.save_user_exams(user, exams["scores"])
        for program in saved:
            SavedProgram.objects.create(user=user, program=program)
        for university in liked:
            Favorite.objects.create(user=user, university=university)
        self.client.force_login(user)
        return user

    def names(self, programs):
        return [p.name for p in programs]


class UniversityPageTests(ProfilePagesTestCase):
    def test_programs_by_score_excluded_at_bottom(self):
        self.program(self.a, self.design, "Дизайн", SAFE)
        self.program(self.a, self.econ, "Экономика")
        self.program(self.a, self.phys, "Физика")
        self.login({"physics": ("on", "manual"), "design": ("off", "manual")})
        context = self.client.get(reverse("university_detail", args=["a"])).context
        # 13: исключённый дизайн внизу, но на странице есть
        self.assertEqual(self.names(context["programs"]), ["Физика", "Экономика", "Дизайн"])
        self.assertIsNotNone(context["programs"][0].chart)  # график для вкладки «Баллы» на месте
        self.assertIsNone(context["featured"])  # единственная с проходными — исключённая

    def test_featured_best_with_passing(self):
        self.program(self.a, self.phys, "Физика без данных")
        self.program(self.a, self.phys, "Физика реально", REAL)
        self.program(self.a, self.econ, "Экономика надёжно", SAFE)
        self.login({"physics": ("on", "manual")}, exams=EXAMS)
        context = self.client.get(reverse("university_detail", args=["a"])).context
        self.assertEqual(context["featured"]["program"].name, "Физика реально")


class ProgramsTabTests(ProfilePagesTestCase):
    """Вкладка «Программы» страницы вуза: «Вам здесь подходят», шанс в строке, папки факультетов, переходы."""

    def page(self, slug="a"):
        return self.client.get(reverse("university_detail", args=[slug]))

    def test_guest_without_scores_and_test(self):
        program = self.program(self.a, self.phys, "Физика", SAFE)
        response = self.page()
        self.assertEqual(response.context["top_matches"], [])
        self.assertFalse(response.context["has_scores"])
        self.assertNotContains(response, "Вам здесь подходят")
        self.assertContains(response, "Введите баллы ЕГЭ")  # одна тихая строка на вкладку
        self.assertContains(response, f'id="program-{program.id}"')
        # Без баллов — предметы в строке, проходной последнего года, шанса нет
        self.assertContains(response, 'class="subjects"')
        self.assertContains(response, "проходной, бюджет, <span class=\"num\">2025</span>")
        self.assertNotContains(response, "у вас")

    def test_with_scores_chance_instead_of_subjects(self):
        safe = self.program(self.a, self.phys, "Физика надёжно", SAFE)
        self.program(self.a, self.econ, "Экономика низко", LOW)
        self.login(exams=EXAMS)
        response = self.page()
        self.assertEqual([i["program"] for i in response.context["top_matches"]], [safe])  # без «не хватает много»
        self.assertContains(response, "Вам здесь подходят")
        self.assertContains(response, f'href="#program-{safe.id}"')
        self.assertContains(response, 'Надёжно · у вас <span class="num">160</span> (<span class="num">+20</span>)')
        self.assertContains(response, 'Надёжно · <span class="num">+20</span>')  # блок сверху и плитка «Проходной»
        self.assertNotContains(response, 'class="subjects"')  # предметы — в подробностях строки
        self.assertContains(response, "Вступительные испытания")
        self.assertNotContains(response, "Введите баллы ЕГЭ")

    def test_paid_chance_says_paid(self):
        """Шанс посчитан по платным местам — в подписи «на платное» (строка, блок сверху, плитка, «Мой список»)."""
        paid = self.program(self.a, self.phys, "Физика платно")
        for code in ("russian", "math"):
            ProgramSubject.objects.create(program=paid, subject=self.subjects[code])
        PassingScore.objects.create(program=paid, year=2025, place_type="paid", score=SAFE,
                                    source_url="https://example.com", checked_at=date(2026, 9, 30))
        self.login(exams=EXAMS, saved=[paid])
        response = self.page()
        self.assertContains(response, 'Надёжно на платное · у вас <span class="num">160</span>')  # строка
        self.assertContains(response, 'Надёжно на платное · <span class="num">+20</span>', count=2)  # блок и плитка
        self.assertContains(self.client.get(reverse("profile")), "Надёжно на платное")  # карточка с show_group

    def test_faculty_dots_unique_by_type(self):
        faculty = Faculty.objects.create(university=self.a, short_name="ФА", name="Факультет")
        math = Direction.objects.create(code="01.03.02", name="Прикладная математика и информатика")
        for direction, name in [(self.econ, "Экономика 1"), (self.econ, "Экономика 2"), (math, "Математика"),
                                (self.phys, "Физика")]:
            Program.objects.create(university=self.a, direction=direction, name=name, faculty=faculty)
        response = self.page()
        # Экономика и математика — один тип (conventional): одна точка, в подсказке обе области, частая первой
        self.assertEqual(response.context["program_groups"][0]["type_codes"], [
            {"type_code": "conventional", "names": "Экономика и финансы, Математика и анализ данных"},
            {"type_code": "investigative", "names": "Физика и энергетика"},
        ])
        self.assertContains(response, 'title="Экономика и финансы, Математика и анализ данных"')

    def test_with_scores_nothing_fits(self):
        self.program(self.a, self.phys, "Физика низко", LOW)
        self.login(exams=EXAMS)
        response = self.page()
        self.assertEqual(response.context["top_matches"], [])
        self.assertNotContains(response, "Вам здесь подходят")
        self.assertContains(response, "С вашими баллами здесь пока нет программ")

    def test_interests_without_scores(self):
        phys = self.program(self.a, self.phys, "Физика")
        self.program(self.a, self.econ, "Экономика")
        self.login({"physics": ("on", "manual")})
        response = self.page()
        self.assertEqual([i["program"] for i in response.context["top_matches"]], [phys])
        self.assertContains(response, "Вам здесь подходят")
        self.assertContains(response, "Введите баллы ЕГЭ")  # шансов нет — строка про баллы остаётся

    def test_open_faculty_of_first_match(self):
        first = Faculty.objects.create(university=self.a, short_name="ФА", name="Первый", position=1)
        second = Faculty.objects.create(university=self.a, short_name="ФБ", name="Второй", position=2)
        low = self.program(self.a, self.econ, "Экономика низко", LOW)
        safe = self.program(self.a, self.phys, "Физика надёжно", SAFE)
        Program.objects.filter(pk=low.pk).update(faculty=first)
        Program.objects.filter(pk=safe.pk).update(faculty=second)
        self.login(exams=EXAMS)
        groups = self.page().context["program_groups"]
        self.assertEqual([(g["faculty"], g["open"], g["fit_count"]) for g in groups], [
            (first, False, 0), (second, True, 1),
        ])

    def test_saved_button_returns_to_row(self):
        program = self.program(self.a, self.phys, "Физика", SAFE)
        self.login(saved=[program])
        response = self.page()
        self.assertEqual(response.context["saved_ids"], {program.id})
        self.assertContains(response, f'name="next" value="/university/a/#program-{program.id}"')
        self.assertContains(response, ">В списке</button>")
        redirect = self.client.post(reverse("toggle_saved", args=[program.id]),
                                    {"next": f"/university/a/#program-{program.id}"})
        self.assertRedirects(redirect, f"/university/a/#program-{program.id}", fetch_redirect_response=False)

    def test_links_lead_to_program_row(self):
        program = self.program(self.a, self.phys, "Физика", SAFE)
        self.login(exams=EXAMS)
        podbor = self.client.get(reverse("podbor"))
        self.assertContains(podbor, f'href="/university/a/#program-{program.id}"')  # _program_card
        page = self.page()
        self.assertContains(page, f'href="#program-{program.id}" class="uni-tile__link"')  # плитка «Проходной»
        self.assertNotContains(page, "#scores")  # вкладки «Баллы» больше нет

    def test_no_query_per_program(self):
        """Число запросов страницы вуза не зависит от числа программ и не выросло с переделкой вкладки.

        Гость — 11, вошедший с баллами и программой в списке — 19; столько же было до переделки:
        шанс, «В мой список» и «Вам здесь подходят» берутся из уже посчитанного профиля и программ.
        """
        saved = self.program(self.a, self.phys, "Физика", SAFE)
        for k in range(5):
            self.program(self.a, self.econ, f"Экономика {k}", REAL + k)
        with self.assertNumQueries(11):
            self.page()
        self.login(exams=EXAMS, saved=[saved])
        with self.assertNumQueries(19):
            self.page()


class SavedListTests(ProfilePagesTestCase):
    def test_order_group_then_match(self):
        dream_phys = self.program(self.a, self.phys, "Физика мечта", DREAM)
        safe_econ = self.program(self.a, self.econ, "Экономика надёжно", SAFE)
        safe_phys = self.program(self.b, self.phys, "Физика надёжно", SAFE)
        low = self.program(self.b, self.design, "Дизайн низко", LOW)
        self.login({"physics": ("on", "manual")}, exams=EXAMS, saved=[low, dream_phys, safe_econ, safe_phys])
        saved = self.client.get(reverse("profile")).context["saved"]
        self.assertEqual([i["program"].name for i in saved], [
            "Физика надёжно", "Экономика надёжно", "Физика мечта", "Дизайн низко",
        ])

    def test_main_interest_hint(self):
        econ = self.program(self.a, self.econ, "Экономика", SAFE)
        self.login({"physics": ("on", "manual")}, saved=[econ])
        hints = self.client.get(reverse("profile")).context["saved_summary"]["hints"]
        self.assertIn("Нет программ по вашему главному интересу: Физика и энергетика", hints)

    def test_no_hint_when_main_interest_in_list(self):
        phys = self.program(self.a, self.phys, "Физика", SAFE)
        self.login({"physics": ("on", "manual")}, saved=[phys])
        hints = self.client.get(reverse("profile")).context["saved_summary"]["hints"]
        self.assertFalse(any("главному интересу" in h for h in hints))


class FavoriteUniversitiesTests(ProfilePagesTestCase):
    def test_19_order_and_stats_line(self):
        saved = self.program(self.a, self.phys, "Физика 1", SAFE)
        self.program(self.a, self.phys, "Физика 2", DREAM)
        self.program(self.b, self.econ, "Экономика", SAFE)
        self.login({"physics": ("on", "manual")}, exams=EXAMS, saved=[saved], liked=[self.b, self.a])
        response = self.client.get(reverse("profile"))
        universities = response.context["universities"]
        self.assertEqual([u.slug for u in universities], ["a", "b"])  # А по счёту выше, хоть лайкнут позже
        self.assertEqual(universities[0].recs_stats, {"in_list": 1, "suitable": 2})
        self.assertEqual(universities[1].recs_stats, {"in_list": 0, "suitable": 0})
        self.assertContains(response, 'В списке: <span class="num">1</span> программа · подходящих: <span class="num">2</span>')
        self.assertContains(response, 'В списке: <span class="num">0</span> программ · подходящих: <span class="num">0</span>')

    def test_feed_card_has_no_stats_line(self):
        self.program(self.a, self.phys, "Физика")
        self.program(self.b, self.phys, "Физика")
        self.login(liked=[self.a])
        self.assertNotContains(self.client.get(reverse("feed")), "В списке:")


class PerspectiveBlockTests(ProfilePagesTestCase):
    def setUp(self):
        self.saved = self.program(self.a, self.phys, "Физика А", SAFE)
        self.program(self.b, self.applied, "Прикладная физика Б", DREAM)

    def test_16_look(self):
        self.login({"physics": ("on", "manual")}, exams=EXAMS, saved=[self.saved])
        response = self.client.get(reverse("profile"))
        self.assertEqual(response.context["promising_mode"], "look")
        self.assertEqual(response.context["promising"], self.applied)
        self.assertContains(response, "Стоит посмотреть")
        self.assertContains(response, "Прикладная физика Б")
        self.assertContains(response, "Мечта, -10")

    def test_17_confirm(self):
        other = self.program(self.b, self.applied, "Прикладная физика Б2", SAFE)
        self.login({"physics": ("on", "manual")}, exams=EXAMS, saved=[self.saved, other])
        response = self.client.get(reverse("profile"))
        self.assertEqual(response.context["promising_mode"], "confirm")
        self.assertContains(response, "Уже в вашем списке")

    def test_18_empty(self):
        self.login(exams=EXAMS)
        response = self.client.get(reverse("profile"))
        self.assertEqual(response.context["promising_mode"], "empty")
        self.assertContains(response, "Пройдите тест или отметьте интересы в подборе.")
        self.assertContains(response, f'href="{reverse("podbor")}" class="btn btn--text">Отметить интересы')

    def test_none(self):
        self.login({"law": ("on", "manual")})  # программ по праву в базе нет
        response = self.client.get(reverse("profile"))
        self.assertEqual(response.context["promising_mode"], "none")
        self.assertContains(response, "В нашей базе пока нет программ по подходящим направлениям.")
