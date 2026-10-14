"""Страница вуза и профиль на профиле интересов (этап 6). Номера сценариев — из плана, 12.1."""
import re
from datetime import date

from django.test import TestCase
from django.urls import reverse

from apps.accounts.models import Favorite, User
from apps.catalog.models import Direction, Faculty, Program
from apps.podbor import services as podbor_services
from apps.podbor.models import SavedProgram
from apps.recs.store import UserStore
from apps.scores.models import PassingScore, ProgramSubject

from . import markup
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


def fit_names(response):
    """Названия программ вуза, которые «подходят» (catalog.views.is_fit — то же определение, что в счётчиках папок)."""
    from apps.catalog.views import is_fit
    from apps.recs.profile import get_profile
    profile = get_profile(response.wsgi_request)
    return [p.name for p in response.context["programs"] if is_fit(p.item, profile)]


class ProgramsTabTests(ProfilePagesTestCase):
    """Вкладка «Программы» страницы вуза: шанс в строке, папки факультетов («N из M подходят»), переходы."""

    def page(self, slug="a"):
        return self.client.get(reverse("university_detail", args=[slug]))

    def test_guest_without_scores_and_test(self):
        program = self.program(self.a, self.phys, "Физика", SAFE)
        response = self.page()
        self.assertEqual(fit_names(response), [])
        self.assertFalse(response.context["has_scores"])
        self.assertContains(response, "Введите баллы ЕГЭ")  # одна тихая строка на вкладку
        self.assertContains(response, f'id="program-{program.id}"')
        # Без баллов — предметы в строке и проходной, шанса нет; «бюджет, 2025» написано один раз над списком
        self.assertContains(response, 'program-row__subjects')
        self.assertContains(response, "проходной </span>140")
        self.assertEqual(response.context["scores_year"], 2025)
        self.assertContains(response, 'Проходной — бюджет, <span class="num">2025</span>, если не указано другое', count=1)
        self.assertNotContains(response, "у вас")
        self.assertNotContains(response, "проходной, бюджет")  # повтор под числом убран

    def test_with_scores_chance_instead_of_subjects(self):
        safe = self.program(self.a, self.phys, "Физика надёжно", SAFE)
        self.program(self.a, self.econ, "Экономика низко", LOW)
        self.login(exams=EXAMS)
        response = self.page()
        self.assertEqual(fit_names(response), ["Физика надёжно"])  # без «не хватает много»
        self.assertContains(response, f'id="program-{safe.id}"')
        # Короткий вид: «Надёжно +20» — в строке и плитке «Проходной»; сумма ЕГЭ — в парах подробностей
        self.assertContains(response, 'Надёжно <span class="num">+20</span>', count=2)
        summary = re.search(r"<summary.*?</summary>", response.content.decode(), re.S).group(0)
        self.assertNotIn("у вас", summary)
        self.assertContains(response, '<dt>Ваша сумма ЕГЭ</dt><dd><span class="num">160</span></dd>')
        self.assertNotContains(response, "у вас")
        self.assertNotContains(response, 'program-row__subjects')  # предметы — в подробностях строки
        self.assertContains(response, "Что сдавать")
        self.assertNotContains(response, "Введите баллы ЕГЭ")
        self.assertContains(response, "<span>Не хватает <span class=\"num\">30</span></span>")  # 160 против 190, коротко

    def test_paid_chance_says_paid(self):
        """Шанс посчитан по платным местам — в подписи «на платное» (строка, плитка, «Мой список»)."""
        paid = self.program(self.a, self.phys, "Физика платно")
        for code in ("russian", "math"):
            ProgramSubject.objects.create(program=paid, subject=self.subjects[code])
        PassingScore.objects.create(program=paid, year=2025, place_type="paid", score=SAFE,
                                    source_url="https://example.com", checked_at=date(2026, 9, 30))
        self.login(exams=EXAMS, saved=[paid])
        response = self.page()
        # В строке и плитке тип мест подписан рядом («платное», «Проходной, платное, 2025») — в шансе его нет;
        self.assertContains(response, '<span class="program-row__fact">платное</span>')
        self.assertNotContains(response, 'Надёжно на платное')
        self.assertContains(response, 'Надёжно <span class="num">+20</span>', count=2)  # строка и плитка
        self.assertContains(self.client.get(reverse("profile")), "Надёжно на платное")  # карточка с show_group

    def faculty_with(self, programs):
        faculty = Faculty.objects.create(university=self.a, short_name="ФА", name="Факультет")
        for direction, name in programs:
            Program.objects.create(university=self.a, direction=direction, name=name, faculty=faculty)

    def test_faculty_dots_colored_by_type_most_frequent_first(self):
        math = Direction.objects.create(code="01.03.02", name="Прикладная математика и информатика")
        self.faculty_with([(self.econ, "Экономика 1"), (self.econ, "Экономика 2"), (math, "Математика"),
                           (self.phys, "Физика"), (self.design, "Дизайн")])
        # Точки не зависят от отмеченности (в том числе у гостя): по одной на тип, частые первыми, серой нет
        for interests in (None, {"physics": ("on", "manual")}):
            if interests:
                self.login(interests)
            response = self.page()
            dots = response.context["program_groups"][0]["type_codes"]
            # Самая частая (экономика и математика, один тип) первой; у равных порядок как в списке программ
            self.assertEqual(dots[0], {"type_code": "conventional", "names": "Экономика и финансы, Математика и анализ данных"})
            self.assertEqual({d["type_code"] for d in dots[1:]}, {"investigative", "artistic"})
            html = response.content.decode()
            header = html[html.index('class="faculty__areas"'):]
            header = header[:header.index("</span></span>")]
            classes = re.findall(r'class="dot([^"]*)"', header)
            self.assertEqual(classes[0], " c--conventional")
            self.assertEqual(sorted(classes[1:]), [" c--artistic", " c--investigative"])

    def test_program_rows_colored_for_all_chosen_only_for_marked_areas(self):
        self.program(self.a, self.phys, "Физика", SAFE)
        self.program(self.a, self.econ, "Экономика", SAFE)
        # Гость: обе строки цветные, выбранных нет, скрытого текста нет
        html = self.page().content.decode()
        self.assertEqual(sorted(markup.program_rows(html)), sorted([
            (" c--investigative", False, False, "Физика"), (" c--conventional", False, False, "Экономика")]))
        self.assertNotIn("выбрана вами", html)
        # С выбранной физикой: цвет прежний, подложка и скрытый текст — только у физики (баллы и «подходит» не мешают)
        self.login({"physics": ("on", "manual")}, exams=EXAMS)
        html = self.page().content.decode()
        self.assertEqual(sorted(markup.program_rows(html)), sorted([
            (" c--investigative", True, True, "Физика"), (" c--conventional", False, False, "Экономика")]))
        panel = html[html.index('id="programs"'):html.index('id="news"')]
        self.assertEqual(panel.count("выбрана вами"), 1)  # во вкладке «Программы» — только у строки физики
        # Плитка «Проходной» цветная
        self.assertRegex(html, r'<article class="[^"]*uni-key c--(?:investigative|conventional)[^"]*">')

    def test_no_top_block_and_no_leftover_context(self):
        self.program(self.a, self.phys, "Физика", SAFE)
        self.login({"physics": ("on", "manual")}, exams=EXAMS)
        response = self.page()
        self.assertNotIn("top_matches", response.context)
        html = response.content.decode()
        for leftover in ("Вам здесь подходят", "uni-top", "top-title"):
            self.assertNotIn(leftover, html)
        # Вкладка открывается сразу строкой/фразой про проходные, без пустого места: первым после заголовка идёт содержимое
        panel = html[html.index('id="programs-title"'):]
        self.assertRegex(panel, r'</h2>\s*(<p class="note uni-programs__year">|<p class="note uni-programs__note">|<div class="card uni-programs)')

    def test_folder_counter_equals_chosen_rows_without_scores(self):
        # Без баллов «подходит» = совпадение с выбранной областью: счётчик папки и подсвеченные строки совпадают
        folder = Faculty.objects.create(university=self.a, short_name="ФА", name="Факультет", position=1)
        for direction, name in [(self.phys, "Физика 1"), (self.phys, "Физика 2"), (self.econ, "Экономика"), (self.design, "Дизайн")]:
            program = self.program(self.a, direction, name)
            Program.objects.filter(pk=program.pk).update(faculty=folder)
        self.login({"physics": ("on", "manual")})
        response = self.page()
        group = response.context["program_groups"][0]
        chosen = [name for _, is_chosen, _, name in markup.program_rows(response.content.decode()) if is_chosen]
        self.assertEqual(sorted(chosen), ["Физика 1", "Физика 2"])
        self.assertEqual((group["fit_count"], group["count"]), (2, 4))
        self.assertContains(response, '<span class="num">2</span> из <span class="num">4</span> подходят')

    def test_save_button_states_on_chosen_and_other_rows(self):
        phys = self.program(self.a, self.phys, "Физика", SAFE)
        econ = self.program(self.a, self.econ, "Экономика", SAFE)
        self.login({"physics": ("on", "manual")}, saved=[phys])
        html = self.page().content.decode()

        def button(name):
            row = next(r for r in html.split('<li class="program')[1:] if f'<span class="program-row__name">{name}' in r)
            m = re.search(r'<button type="submit" form="save-\d+" class="([^"]*)" aria-pressed="(\w+)" title="([^"]*)"', row)
            return m.groups()
        # Программа в списке: закладка нажата («Убрать из списка»); не в списке: контур («В мой список»)
        self.assertEqual(button("Физика"), ("like program-row__save", "true", "Убрать из списка"))
        self.assertEqual(button("Экономика"), ("like program-row__save", "false", "В мой список"))
        # Кнопки лежат внутри summary и привязаны к отдельной форме (клик по кнопке строку не раскрывает)
        self.assertEqual(len(re.findall(r'<form method="post" action="/program/\d+/save/" id="save-\d+" hidden', html)), 2)
        # Состояние «в списке» не зависит от выбранности: после сохранения экономики она тоже «В списке»
        SavedProgram.objects.create(user=User.objects.get(), program=econ)
        html = self.page().content.decode()
        self.assertEqual(button("Экономика"), ("like program-row__save", "true", "Убрать из списка"))

    def test_saved_card_in_profile_uses_same_saved_state(self):
        phys = self.program(self.a, self.phys, "Физика", SAFE)
        self.login(saved=[phys], exams=EXAMS)
        html = self.client.get(reverse("profile")).content.decode()
        self.assertIn('<button type="submit" class="like" aria-pressed="true" title="Убрать из списка" ', html)

    def test_tile_areas_chosen_only_for_marked(self):
        self.program(self.a, self.phys, "Физика")
        self.program(self.a, self.econ, "Экономика")
        self.login({"economics": ("on", "manual")})
        rows, _ = markup.tile_rows(self.page().content.decode())
        self.assertEqual(rows, [(" c--conventional", True, True, "Экономика и финансы"),
                                (" c--investigative", False, False, "Физика и энергетика")])

    def dvi_program(self, passing, name="С ДВИ", direction=None):
        """Программа, где кроме русского и математики нужно творческое испытание вуза (ДВИ). EXAMS дают 160."""
        program = self.program(self.a, direction or self.design, name, passing)
        ProgramSubject.objects.create(program=program, subject=self.subjects["creative"])
        return program

    def test_dvi_counts_as_fit_and_short_caption(self):
        dvi = self.dvi_program(190)  # ЕГЭ 160, проходной 190 → за ДВИ нужно 30
        self.login(exams=EXAMS)
        response = self.page()
        self.assertEqual(response.context["any_fit"], True)
        self.assertEqual(fit_names(response), ["С ДВИ"])
        self.assertEqual([(p, p.item["group"]) for p in response.context["programs"]], [(dvi, "dvi")])
        self.assertNotContains(response, "По вашим баллам и интересам подходящих программ не найдено")
        # Коротко «С ДВИ · от 30» (значок .chance--dvi) — в строке и плитке «Проходной»;
        # полный текст — в подробностях
        self.assertContains(response, 'chance--dvi" aria-hidden="true"></span><span>С ДВИ · от <span class="num">30</span>', count=2)
        summary = re.search(r"<summary.*?</summary>", response.content.decode(), re.S).group(0)
        self.assertNotIn("Нужно сдать ДВИ", summary)
        self.assertContains(response, "минимум на 30 баллов (бюджет")
        # Папки считают ДВИ как «подходит» — так же, как «подходящая программа» в профиле
        faculty = Faculty.objects.create(university=self.a, short_name="ФА", name="Факультет")
        Program.objects.filter(pk=dvi.pk).update(faculty=faculty)
        self.assertEqual(self.page().context["program_groups"][0]["fit_count"], 1)

    def test_card_tag_keeps_dvi_label(self):
        """Метка группы в карточке «Моего списка» — та же _chance.html без compact: «С ДВИ», без «от N»."""
        dvi = self.dvi_program(190)
        self.login(exams=EXAMS, saved=[dvi])
        response = self.client.get(reverse("profile"))
        self.assertContains(response, '<span class="chance chance--dvi" aria-hidden="true"></span><span>С ДВИ</span>')

    def test_dvi_enough_and_impossible(self):
        self.dvi_program(150, "ЕГЭ хватает")  # одних ЕГЭ достаточно → надёжно, ДВИ на минимум
        self.dvi_program(400, "Не хватит", self.econ)
        self.login(exams=EXAMS)
        response = self.page()
        self.assertContains(response, "Не хватит даже с ДВИ")
        self.assertEqual(fit_names(response), ["ЕГЭ хватает"])  # «не хватит» не подходит
        self.assertContains(response, 'Надёжно <span class="num">+10</span>')

    def test_no_fit_phrase_only_when_nothing_fits(self):
        self.program(self.a, self.phys, "Физика низко", LOW)
        self.login(exams=EXAMS)
        self.assertContains(self.page(), "По вашим баллам и интересам подходящих программ не найдено")
        self.dvi_program(190)
        self.assertNotContains(self.page(), "По вашим баллам и интересам подходящих программ не найдено")

    def test_short_reasons_in_row(self):
        unfit = self.program(self.a, self.phys, "Нужна физика", SAFE)
        ProgramSubject.objects.create(program=unfit, subject=self.subjects["physics"])
        no_scores = self.program(self.a, self.econ, "Без проходных")
        for code in ("russian", "math"):  # предметы указаны, проходных нет
            ProgramSubject.objects.create(program=no_scores, subject=self.subjects[code])
        self.login(exams=EXAMS)
        response = self.page()
        self.assertContains(response, "<span>Нужен ЕГЭ: Физика</span>")
        self.assertContains(response, "<span>Нет проходных</span>")
        # Короткая причина совпадает с полным текстом, «Нет проходных» строка уже сказала — в подробностях их нет
        self.assertNotContains(response, '<p class="program-row__problem">Нужен ЕГЭ: Физика')
        self.assertNotContains(response, 'program-row__problem">Нет проходных баллов')

    def test_study_form_only_when_not_full_time(self):
        full = self.program(self.a, self.phys, "Очная", SAFE)
        part = self.program(self.a, self.econ, "Заочная", SAFE)
        Program.objects.filter(pk=part.pk).update(study_form="part")
        programs = {p.name: p for p in self.page().context["programs"]}
        self.assertIsNone(programs["Очная"].form_note)
        self.assertEqual(programs["Заочная"].form_note, "заочная")
        self.assertTrue(full.id)

    def test_deviations_from_budget_and_last_year(self):
        usual = self.program(self.a, self.phys, "Бюджет 2025", SAFE)
        paid = self.program(self.a, self.econ, "Платное 2024")
        PassingScore.objects.create(program=paid, year=2024, place_type="paid", score=SAFE,
                                    source_url="https://example.com", checked_at=date(2026, 9, 30))
        response = self.page()
        self.assertEqual(response.context["scores_year"], 2025)
        programs = {p.name: p for p in response.context["programs"]}
        self.assertEqual((programs[usual.name].score_kind, programs[usual.name].score_year), (None, None))
        self.assertEqual((programs[paid.name].score_kind, programs[paid.name].score_year), ("платное", 2024))
        self.assertContains(response, '<span class="program-row__fact">платное</span><span class="program-row__fact num">2024</span>')

    def test_chart_values_in_details(self):
        program = self.program(self.a, self.phys, "С графиком", SAFE)
        for year, score in ((2023, 130), (2024, 150)):
            PassingScore.objects.create(program=program, year=year, place_type="budget", score=score,
                                        source_url="https://example.com", checked_at=date(2026, 9, 30))
        response = self.page()
        self.assertContains(response, "Проходной по годам")
        self.assertContains(response, 'class="chart__value num"', count=3)  # числа у точек бюджетной линии
        self.assertNotContains(response, "chart--dense")
        self.assertNotContains(response, "<table")  # таблицы по годам нет — числа на графике
        for year in range(2018, 2023):  # 8 лет: на телефоне подписываем только первую и последнюю точки
            PassingScore.objects.create(program=program, year=year, place_type="budget", score=100 + year % 7,
                                        source_url="https://example.com", checked_at=date(2026, 9, 30))
        self.assertContains(self.page(), "chart--dense")

    def test_with_scores_nothing_fits(self):
        self.program(self.a, self.phys, "Физика низко", LOW)
        self.login(exams=EXAMS)
        response = self.page()
        self.assertEqual(fit_names(response), [])
        self.assertContains(response, "По вашим баллам и интересам подходящих программ не найдено")

    def test_interests_without_scores(self):
        phys = self.program(self.a, self.phys, "Физика")
        self.program(self.a, self.econ, "Экономика")
        self.login({"physics": ("on", "manual")})
        response = self.page()
        self.assertEqual(fit_names(response), ["Физика"])
        self.assertContains(response, "Введите баллы ЕГЭ")  # шансов нет — строка про баллы остаётся

    def test_faculties_closed_by_default(self):
        first = Faculty.objects.create(university=self.a, short_name="ФА", name="Первый", position=1)
        second = Faculty.objects.create(university=self.a, short_name="ФБ", name="Второй", position=2)
        low = self.program(self.a, self.econ, "Экономика низко", LOW)
        safe = self.program(self.a, self.phys, "Физика надёжно", SAFE)
        Program.objects.filter(pk=low.pk).update(faculty=first)
        Program.objects.filter(pk=safe.pk).update(faculty=second)
        self.login(exams=EXAMS)
        groups = self.page().context["program_groups"]
        self.assertEqual([(g["faculty"], g["fit_count"]) for g in groups], [(first, 0), (second, 1)])
        html = self.page().content.decode()
        self.assertEqual(len(re.findall(r'<details class="faculty">', html)), 2)
        self.assertNotRegex(html, r'<details class="(?:faculty|program-row)"[^>]*\sopen')

    def test_nothing_open_without_anchor(self):
        # Одна папка, есть подходящие программы, есть витрина: всё равно ни одной раскрытой папки и строки
        folder = Faculty.objects.create(university=self.a, short_name="ФА", name="Единственный", position=1)
        for name in ("Физика надёжно", "Физика реально"):
            program = self.program(self.a, self.phys, name, SAFE)
            Program.objects.filter(pk=program.pk).update(faculty=folder)
        self.login({"physics": ("on", "manual")}, exams=EXAMS)
        response = self.page()
        self.assertTrue(fit_names(response))
        html = response.content.decode()
        self.assertEqual(len(re.findall(r'<details class="faculty">', html)), 1)
        self.assertEqual(len(re.findall(r'<details class="program-row"', html)), 2)
        self.assertNotRegex(html, r'<details class="(?:faculty|program-row)"[^>]*\sopen')

    def test_saved_button_returns_to_row(self):
        program = self.program(self.a, self.phys, "Физика", SAFE)
        self.login(saved=[program])
        response = self.page()
        self.assertEqual(response.context["saved_ids"], {program.id})
        self.assertContains(response, f'name="next" value="/university/a/#program-{program.id}"')
        self.assertContains(response, 'aria-pressed="true" title="Убрать из списка"')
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

    def test_disclosure_script_loaded_before_tabs(self):
        """Плавное раскрытие (disclosure.js) подключено до tabs.js: tabs.js раскрывает через window.navDisclosure."""
        self.program(self.a, self.phys, "Физика", SAFE)
        html = self.page().content.decode()
        self.assertIn("js/disclosure.js", html)
        self.assertLess(html.index("js/disclosure.js"), html.index("js/tabs.js"))

    def test_no_query_per_program(self):
        """Число запросов страницы вуза не зависит от числа программ и не выросло с переделкой вкладки.

        Гость — 13, вошедший с баллами и программой в списке — 21 (из них 2 — уровни программ и вузов
        для счёта, на всю базу сразу): шанс и «В мой список» берутся из уже посчитанного профиля и программ.
        """
        saved = self.program(self.a, self.phys, "Физика", SAFE)
        for k in range(5):
            self.program(self.a, self.econ, f"Экономика {k}", REAL + k)
        with self.assertNumQueries(13):
            self.page()
        self.login(exams=EXAMS, saved=[saved])
        with self.assertNumQueries(21):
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
        self.assertIn("Нет программ по вашей главной области: Физика и энергетика", hints)

    def test_no_hint_when_main_interest_in_list(self):
        phys = self.program(self.a, self.phys, "Физика", SAFE)
        self.login({"physics": ("on", "manual")}, saved=[phys])
        hints = self.client.get(reverse("profile")).context["saved_summary"]["hints"]
        self.assertFalse(any("главной области" in h for h in hints))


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


class ProgramsTabFitTests(ProfilePagesTestCase):
    """«Подходит» на странице вуза: одно определение (интересы + группа шанса) для папок, блока сверху и фразы."""

    def page(self, slug="a"):
        return self.client.get(reverse("university_detail", args=[slug]))

    def folder(self, *programs):
        faculty = Faculty.objects.create(university=self.a, short_name="ФА", name="Факультет")
        Program.objects.filter(pk__in=[p.pk for p in programs]).update(faculty=faculty)

    def test_excluded_area_does_not_fit(self):
        phys = self.program(self.a, self.phys, "Физика", SAFE)
        design = self.program(self.a, self.design, "Дизайн", SAFE)
        self.folder(phys, design)
        self.login({"design": ("off", "manual")}, exams=EXAMS)
        response = self.page()
        self.assertEqual(response.context["program_groups"][0]["fit_count"], 1)
        self.assertContains(response, '<span class="num">1</span> из <span class="num">2</span> подходит')
        self.assertEqual(fit_names(response), ["Физика"])

    def test_interest_removed_folder_does_not_say_all_fit(self):
        """Интерес отмечен только у физики: программы остальных областей папку «все подходят» не делают."""
        progs = [self.program(self.a, d, name, SAFE) for d, name in
                 [(self.phys, "Физика"), (self.econ, "Экономика"), (self.design, "Дизайн"), (self.econ, "Экономика 2")]]
        self.folder(*progs)
        self.login({"physics": ("on", "manual")}, exams=EXAMS)
        response = self.page()
        self.assertEqual(response.context["program_groups"][0]["fit_count"], 1)
        self.assertNotContains(response, "все <span")
        self.assertContains(response, '<span class="num">1</span> из <span class="num">4</span> подходит')

    def test_no_interests_group_decides(self):
        progs = [self.program(self.a, self.phys, "Физика", SAFE), self.program(self.a, self.econ, "Экономика", REAL),
                 self.program(self.a, self.design, "Дизайн", LOW)]
        self.folder(*progs)
        self.login(exams=EXAMS)
        response = self.page()
        self.assertEqual(response.context["program_groups"][0]["fit_count"], 2)
        self.assertTrue(response.context["any_fit"])
        self.assertFalse(response.context["interests_empty"])

    def test_one_saved_program_is_not_an_interest(self):
        saved = self.program(self.b, self.phys, "Физика Б", SAFE)
        progs = [self.program(self.a, self.phys, "Физика", SAFE), self.program(self.a, self.econ, "Экономика", SAFE)]
        self.folder(*progs)
        self.login(exams=EXAMS, saved=[saved])
        self.assertEqual(self.page().context["program_groups"][0]["fit_count"], 2)  # слабый сигнал область не отбирает

    def test_interests_partly_match(self):
        progs = [self.program(self.a, self.phys, "Физика", SAFE), self.program(self.a, self.phys, "Физика 2", LOW),
                 self.program(self.a, self.econ, "Экономика", SAFE)]
        self.folder(*progs)
        self.login({"physics": ("on", "manual")}, exams=EXAMS)
        response = self.page()
        self.assertEqual(response.context["program_groups"][0]["fit_count"], 1)  # физика+LOW — группа не та
        self.assertEqual(fit_names(response), ["Физика"])

    def test_interests_without_programs_in_university(self):
        self.program(self.a, self.econ, "Экономика", SAFE)
        self.login({"physics": ("on", "manual")}, exams=EXAMS)
        response = self.page()
        self.assertEqual(fit_names(response), [])
        self.assertContains(response, "В этом вузе нет программ по выбранным областям")
        self.assertNotContains(response, "По вашим баллам и интересам подходящих программ не найдено")
        # без баллов — то же
        self.client.logout()
        User.objects.all().delete()
        self.login({"physics": ("on", "manual")})
        self.assertContains(self.page(), "В этом вузе нет программ по выбранным областям")

    def test_about_tile_is_always_a_link(self):
        self.a.description = ""
        self.a.website = "https://a.example.com"
        self.a.save()
        response = self.page()
        self.assertContains(response, '<a href="#about" class="uni-tile__link" data-tab-link>О вузе</a>')
        self.assertContains(response, "Описание пока не добавлено.", count=1)  # в плитке; во вкладке — справка
        self.assertContains(response, f"{self.a.name}, {self.a.city}.")
        self.assertContains(response, 'rel="noopener">Сайт вуза</a>', count=2)  # шапка и вкладка

    def test_safe_with_dvi_says_and_dvi(self):
        program = self.program(self.a, self.design, "Дизайн с ДВИ", 140)  # ЕГЭ 160 хватает, но нужно ещё ДВИ
        ProgramSubject.objects.create(program=program, subject=self.subjects["creative"])
        self.login(exams=EXAMS)
        response = self.page()
        item = response.context["programs"][0].item
        self.assertEqual((item["group"], bool(item["dvi"])), ("safe", True))
        # строка: значок «надёжно» и пометка; плитка «Проходной» — то же
        self.assertContains(response, 'chance chance--safe" aria-hidden="true"></span><span>Надёжно <span class="num">+20</span> · и ДВИ</span>', count=2)

    def test_form_note_in_row(self):
        part = self.program(self.a, self.phys, "Заочная физика", SAFE)
        Program.objects.filter(pk=part.pk).update(study_form="part")
        self.login(exams=EXAMS)
        self.assertContains(self.page(), '<span class="program-row__fact">заочная</span>')

    def test_legend_only_with_scores(self):
        self.program(self.a, self.phys, "Физика", SAFE)
        legend = "+ — запас баллов над проходным прошлого года; ДВИ — вступительное испытание вуза"
        self.assertNotContains(self.page(), legend)
        self.login(exams=EXAMS)
        self.assertContains(self.page(), legend, count=1)

    def test_details_pairs_order_and_exam_sum(self):
        program = self.program(self.a, self.phys, "Физика", SAFE)
        Program.objects.filter(pk=program.pk).update(department="ФН7 - Физика", duration_years=4, tuition_fee=300000)
        self.login(exams=EXAMS)
        html = self.page().content.decode()
        pairs = re.search(r'<dl class="program-row__pairs">(.*?)</dl>', html, re.S).group(1)
        labels = re.findall(r"<dt>(.*?)</dt>", pairs)
        self.assertEqual(labels, ["Направление", "Область", "Срок", "Стоимость", "Ваша сумма ЕГЭ"])  # кафедры в строке нет
        self.assertNotIn("у вас", html)

    def test_two_years_as_text_not_chart(self):
        program = self.program(self.a, self.phys, "Физика", 253)
        for year, kind, score in [(2024, "budget", 251), (2024, "paid", 180), (2025, "paid", 190)]:
            PassingScore.objects.create(program=program, year=year, place_type=kind, score=score,
                                        source_url="https://example.com", checked_at=date(2026, 9, 30))
        PassingScore.objects.filter(program=program, year=2025, place_type="budget").update(score=255)
        html = self.page().content.decode()
        history = re.search(r'<div class="program-row__history">(.*?)</div>', html, re.S).group(1)
        self.assertIn('<span class="num">2024</span> — <span class="num">251</span>', history)
        self.assertIn('<span class="num">2025</span> — <span class="num">255</span>', history)
        self.assertIn("платное", history)
        self.assertNotIn("program-row__chart", html)  # график в подробностях не рисуем (мини в плитке остаётся)

    def test_details_only_when_something_to_show(self):
        """Строка раскрывается, если в подробностях есть что-то кроме направления и «нет проходных / предметы не указаны»."""
        empty = self.program(self.a, self.phys, "Совсем ничего")  # без предметов и проходных
        self.login(exams=EXAMS)
        programs = {p.name: p for p in self.page().context["programs"]}
        self.assertFalse(programs["Совсем ничего"].has_details)
        no_scores = self.program(self.a, self.econ, "Без проходных")
        for code in ("russian", "math"):
            ProgramSubject.objects.create(program=no_scores, subject=self.subjects[code])
        programs = {p.name: p for p in self.page().context["programs"]}
        self.assertTrue(programs["Без проходных"].has_details)  # предметы есть — «Что сдавать» не пусто


class ProgramsTabPhrasesTests(ProfilePagesTestCase):
    """Фразы над списком программ не путаются: «С вашими баллами…» и «По вашим интересам…» не бывают вместе."""

    SCORES = "По вашим баллам и интересам подходящих программ не найдено"
    INTERESTS = "В этом вузе нет программ по выбранным областям"

    def page(self):
        return self.client.get(reverse("university_detail", args=["a"]))

    def assertPhrases(self, response, scores=False, interests=False):
        self.assertEqual((self.SCORES in response.content.decode(), self.INTERESTS in response.content.decode()),
                         (scores, interests))

    def test_1_scores_no_interests_no_fit(self):
        self.program(self.a, self.phys, "Физика", LOW)
        self.login(exams=EXAMS)
        self.assertPhrases(self.page(), scores=True)

    def test_2_interests_without_such_areas(self):
        self.program(self.a, self.econ, "Экономика", LOW)  # и с баллами не проходит, но область не та
        self.login({"physics": ("on", "manual")}, exams=EXAMS)
        self.assertPhrases(self.page(), interests=True)
        self.client.logout()
        User.objects.all().delete()
        self.login({"physics": ("on", "manual")})  # без баллов — то же
        self.assertPhrases(self.page(), interests=True)

    def test_3_interest_area_present_but_scores_too_low(self):
        self.program(self.a, self.phys, "Физика", LOW)
        self.login({"physics": ("on", "manual")}, exams=EXAMS)
        self.assertPhrases(self.page(), scores=True)

    def test_4_scores_and_interests_match(self):
        self.program(self.a, self.phys, "Физика", SAFE)
        self.login({"physics": ("on", "manual")}, exams=EXAMS)
        response = self.page()
        self.assertEqual(fit_names(response), ["Физика"])
        self.assertPhrases(response)


class ChosenStylesTests(TestCase):
    """Отметка выбранной области — один приём «градиент от точки»: токены, запасной вид и то, чего больше нет.
    Проверка по исходникам стилей (рендер страницы цвет не показывает)."""

    def css(self):
        import pathlib
        return {p.name: p.read_text() for p in pathlib.Path("static/css").glob("*.css")}

    def test_old_tokens_and_border_gone(self):
        for name, text in self.css().items():
            for old in ("pick-ring", "--pick-bg", "--row-tint"):
                self.assertNotIn(old, text, f"{old} в {name}")

    def test_tokens_defined_once_with_both_themes_and_fallback(self):
        components = self.css()["components.css"]
        for token in ("--pick-from", "--pick-from-hover", "--pick-r", "--pick-glow", "--pick-x", "--pick-y",
                      "--pick-core", "--pick-core-from", "--pick-now", "--pick-grad"):
            self.assertIn(f"{token}:", components)
        self.assertEqual(components.count("@property --pick-now"), 1)
        # Основной вид — в @supports color-mix in oklch, отдельно для светлой темы; запасной (--c-tint) вне него
        block = components[components.index("@supports (background: color-mix(in oklch, red, blue))"):]
        block = block[:block.index("\n}\n")]
        self.assertIn('[data-theme="light"] .is-chosen', block)
        self.assertIn("color-mix(in oklch, var(--c)", block)
        base = components[components.index(".is-chosen,\n.chip {\n  --pick-x"):components.index("@supports (background: color-mix(in oklch")]
        self.assertIn("--pick-from: var(--c-tint);", base)
        self.assertNotIn("color-mix", base)  # без поддержки ничего не ломается и не становится серым
        self.assertNotIn("grey", components[components.index("--pick-glow:"):components.index("--pick-glow:") + 200])

    def test_light_comes_from_the_dot(self):
        """Свет — круг (не эллипс) с центром в точке; в светлой теме он тёмный (чернила --c-ink), в тёмной — цвет типа."""
        components = self.css()["components.css"]
        self.assertIn("radial-gradient(circle max(1px, calc(var(--pick-r) * var(--pick-k))) at var(--pick-x) var(--pick-y)", components)
        self.assertNotIn("ellipse", components.replace("эллипс", ""))  # свет идёт кругом, как от лампы
        self.assertNotIn("linear-gradient(to right", components)  # прежний градиент слева направо снят
        block = components[components.index("@supports (background: color-mix(in oklch, red, blue))"):]
        block = block[:block.index("\n}\n")]
        dark, light = block.split('[data-theme="light"] .is-chosen')
        self.assertIn("var(--c) 24%", dark)
        self.assertIn("color-mix(in oklch, var(--c) 55%, var(--c-ink))", light)
        self.assertNotIn("0 0 12px", light)  # светлая: ободок без свечения

    def test_chip_light_grows_from_the_dot(self):
        """Отметка чипа в фильтре — анимация: круг света растёт из точки (--pick-k 0 → 1), а не раскрывается прямоугольником."""
        components = self.css()["components.css"]
        self.assertIn('@property --pick-k { syntax: "<number>"; inherits: true; initial-value: 1; }', components)
        before = components[components.index(".chip::before {\n  content"):]
        before = before[:before.index("\n}\n")]
        self.assertIn("--pick-k: 0;", before)
        self.assertIn("--pick-k var(--dur-reveal) var(--ease-float)", before)
        self.assertNotIn("clip-path", before)
        # отмена — тоже анимация: прозрачность гаснет в конце сжатия, а не сразу; включение — без задержки
        self.assertIn("opacity var(--dur-fast) var(--ease) calc(var(--dur-reveal) - var(--dur-fast))", before)
        self.assertIn(".chip:has(.chip__input:checked)::before { opacity: 1; --pick-k: 1; transition: opacity var(--dur-fast) var(--ease), --pick-k var(--dur-reveal) var(--ease-float); }", components)
        # градиент пересчитывается на самом ::before (и запасной, и с ядром): иначе его --pick-k не действует
        self.assertIn(".is-chosen,\n.chip,\n.chip::before {\n  --pick-grad:", components)
        self.assertIn("  .chip,\n  .chip::before {", components)

    def test_dot_position_is_measured_where_it_varies(self):
        """Плитка типа (инструкция) и строка программы (страница вуза): центр света замеряет pick-light.js."""
        import pathlib
        script = pathlib.Path("static/js/pick-light.js").read_text()
        for needle in ("--pick-x", "--pick-y", ".program.is-chosen", ".type-tile.is-chosen"):
            self.assertIn(needle, script)
        for page in ("apps/catalog/templates/catalog/university_detail.html", "templates/guide.html"):
            self.assertIn("js/pick-light.js", pathlib.Path(page).read_text(), page)
        pages = self.css()["pages.css"]
        self.assertIn("--pick-y: 3.1rem;", pages)  # запасные значения без JS
        self.assertIn("--pick-y: calc(var(--card-pad) + 72px", pages)

    def test_glow_only_on_chosen_dot(self):
        css = self.css()
        # Светится точка выбранной области и точка отмеченного чипа фильтра — больше нигде
        self.assertEqual(css["components.css"].count("box-shadow: var(--pick-glow)"), 2)
        self.assertIn(".is-chosen .dot { box-shadow: var(--pick-glow); }", css["components.css"])
        self.assertIn(".chip:has(.chip__input:checked) .dot { box-shadow: var(--pick-glow); }", css["components.css"])
        self.assertNotIn("program-row__save {\n  --btn-bg", css["pages.css"])  # закладка строки не тонируется


class StoryAnimationsTests(TestCase):
    """Анимации главной не должны дёргать ленту предметов: маршрут и лента — в своих слоях, пунктир не 60 раз в секунду."""

    def pages(self):
        import pathlib
        return pathlib.Path("static/css/pages.css").read_text()

    def test_route_has_own_layer(self):
        pages = self.pages()
        route = pages[pages.index(".story-route { display: none;"):]
        self.assertIn("will-change: transform;", route[:route.index("}")])

    def test_route_march_in_half_pixel_steps(self):
        self.assertIn("animation: route-march 1.4s steps(22) infinite;", self.pages())

    def test_reel_track_is_composited(self):
        pages = self.pages()
        self.assertIn(".reel__track { animation: reel-up 28s linear infinite; will-change: transform; }", pages)


class GrainTests(TestCase):
    """Зерно бумаги: у каждой темы свой SVG-шум (docs/redesign-v5/PROMPT.md, 3.4) — на тёмной светлый и тише,
    на светлой тёплый тёмный; фон body берёт его из --grain."""

    def test_grain_per_theme(self):
        import pathlib
        tokens = pathlib.Path("static/css/tokens.css").read_text()
        dark = tokens[tokens.index(':root,\n[data-theme="dark"] {'):tokens.index("/* ---------- светлая тема")]
        light = tokens[tokens.index("/* ---------- светлая тема"):]
        self.assertIn("0 0 0 0 0.95  0 0 0 0 0.9  0 0 0 0 0.82  0 0 0 .05 0", dark)
        self.assertIn("0 0 0 0 0.35  0 0 0 0 0.3  0 0 0 0 0.25  0 0 0 .08 0", light)
        self.assertIn("background: var(--grain) repeat;", pathlib.Path("static/css/base.css").read_text())
