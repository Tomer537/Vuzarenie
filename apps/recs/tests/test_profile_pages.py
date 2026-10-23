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
        self.assertIsNotNone(context["programs"][0].chart)  # график для подробностей строки на месте
        self.assertNotIn("featured", context)  # плитки «Проходной» в шапке больше нет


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
        self.assertContains(response, f'id="program-{program.id}"')
        # Без баллов — у числа только «проходной 2025», без запаса; предметы — в «Что сдавать» раскрытой строки
        self.assertContains(response, '<span class="pscore"><b>140</b><span>проходной 2025</span></span>')
        self.assertContains(response, "Что сдавать")
        self.assertNotContains(response, "запас")
        self.assertNotContains(response, "Как посчитали")
        # Гость без областей: число программ — в подписи, абзаца под названием нет, просьбы ввести баллы тоже
        self.assertContains(response, '<p class="label">Долгопрудный · 1 программа</p>')
        self.assertNotContains(response, 'class="comp uni-sum"')
        self.assertNotContains(response, "Введите баллы")

    def test_with_scores_chance_instead_of_subjects(self):
        safe = self.program(self.a, self.phys, "Физика надёжно", SAFE)
        self.program(self.a, self.econ, "Экономика низко", LOW)
        self.login(exams=EXAMS)
        response = self.page()
        self.assertEqual(fit_names(response), ["Физика надёжно"])  # без «не хватает много»
        self.assertContains(response, f'id="program-{safe.id}"')
        # Шанс — подписью у числа в строке; из чего сложилась сумма — «Как посчитали» в раскрытой части
        self.assertContains(response, '<span>проходной 2025 · <em>запас +20</em></span>', count=1)
        self.assertContains(response, '<span>проходной 2025 · <em>не хватает 30</em></span>', count=1)  # 160 против 190
        html = response.content.decode()
        summary = re.search(r"<summary.*?</summary>", html, re.S).group(0)
        self.assertNotIn("Как посчитали", summary)
        self.assertRegex(html, r"<li>Как посчитали: русский язык 80 \+ [^<]*80 = <b>160</b></li>")
        self.assertContains(response, "Что сдавать")
        self.assertNotContains(response, "Введите баллы")

    def test_paid_chance_says_paid(self):
        """Бюджетных мест нет — шанс по платным, у числа «проходной 2025, только платное», то же в «Моём списке» профиля."""
        paid = self.program(self.a, self.phys, "Физика платно")
        for code in ("russian", "math"):
            ProgramSubject.objects.create(program=paid, subject=self.subjects[code])
        PassingScore.objects.create(program=paid, year=2025, place_type="paid", score=SAFE,
                                    source_url="https://example.com", checked_at=date(2026, 9, 30))
        self.login(exams=EXAMS, saved=[paid])
        response = self.page()
        self.assertContains(response, '<span>проходной 2025, только платное · <em>запас +20</em></span>', count=1)
        self.assertNotContains(response, "Надёжно на платное")
        # «Мой список» в профиле — та же строка программы: группа словом в мете, у числа «платное»
        profile = self.client.get(reverse("profile"))
        self.assertContains(profile, " · надёжно · ")
        self.assertContains(profile, "<span>проходной 2025, только платное · <em>запас +20</em></span>", count=1)

    def faculty_with(self, programs):
        faculty = Faculty.objects.create(university=self.a, short_name="ФА", name="Факультет")
        for direction, name in programs:
            Program.objects.create(university=self.a, direction=direction, name=name, faculty=faculty)

    def test_faculty_header_without_dots_area_word_colored(self):
        """Точек типов в заголовке факультета больше нет (PROMPT 6.7): цвет типа — у слова области в строке,
        у всех строк и у гостя, и у вошедшего; залита только выбранная область."""
        math = Direction.objects.create(code="01.03.02", name="Прикладная математика и информатика")
        self.faculty_with([(self.econ, "Экономика 1"), (self.econ, "Экономика 2"), (math, "Математика"),
                           (self.phys, "Физика"), (self.design, "Дизайн")])
        for interests in (None, {"physics": ("on", "manual")}):
            if interests:
                self.login(interests)
            response = self.page()
            self.assertNotIn("type_codes", response.context["program_groups"][0])
            html = response.content.decode()
            header = html[html.index('<summary class="fac">'):]
            header = header[:header.index("</summary>")]
            self.assertNotIn("dot", header)
            rows = {name: cls for cls, _, _, name in markup.program_rows(html)}
            self.assertEqual(rows, {"Экономика 1": " c--conventional", "Экономика 2": " c--conventional",
                                    "Математика": " c--conventional", "Физика": " c--investigative",
                                    "Дизайн": " c--artistic"})
            filled = re.findall(r'<span class="a fill is-on">([^<]*)</span>', html)
            self.assertEqual(filled, ["Физика"] if interests else [])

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
        # Плиток шапки («Проходной», «Области») больше нет — цвет выбранного только в строках
        self.assertNotIn("uni-key", html)
        self.assertNotIn("uni-areas", html)

    def test_no_top_block_and_no_leftover_context(self):
        self.program(self.a, self.phys, "Физика", SAFE)
        self.login({"physics": ("on", "manual")}, exams=EXAMS)
        response = self.page()
        self.assertNotIn("top_matches", response.context)
        html = response.content.decode()
        for leftover in ("Вам здесь подходят", "uni-top", "top-title", "uni-tile", "uni-key", "uni-areas", "uni-side"):
            self.assertNotIn(leftover, html)
        # Вкладка открывается сразу списком: первым после заголовка идёт список, без тихих строк над ним
        panel = html[html.index('id="programs-title"'):]
        self.assertRegex(panel, r'</h2>\s*(<div class="uni-exams" data-exams-host hidden>.*?</div>\s*)?'
                                r'<div data-exams-refresh="programs">\s*(<div class="uni-faculties">|<div class="uni-progs">)')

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
            row = next(r for r in html.split('<div class="prog uprog')[1:] if f'<span class="pname">{name}' in r)
            m = re.search(r'<button type="submit" form="save-\d+" class="([^"]*)" aria-pressed="(\w+)"[^>]*>([^<]*)</button>', row)
            return m.groups()
        # Программа в списке: пилюля залита («В списке»); не в списке: контур («В список»)
        self.assertEqual(button("Физика"), ("save", "true", "В списке"))
        self.assertEqual(button("Экономика"), ("save", "false", "В список"))
        # Кнопки лежат внутри summary и привязаны к отдельной форме (клик по кнопке строку не раскрывает)
        self.assertEqual(len(re.findall(r'<form method="post" action="/program/\d+/save/" id="save-\d+" hidden', html)), 2)
        # Состояние «в списке» не зависит от выбранности: после сохранения экономики она тоже «В списке»
        SavedProgram.objects.create(user=User.objects.get(), program=econ)
        html = self.page().content.decode()
        self.assertEqual(button("Экономика"), ("save", "true", "В списке"))

    def test_saved_card_in_profile_uses_same_saved_state(self):
        phys = self.program(self.a, self.phys, "Физика", SAFE)
        self.login(saved=[phys], exams=EXAMS)
        html = self.client.get(reverse("profile")).content.decode()
        self.assertIn('class="save" data-like-key="program-%d" data-on="В списке" data-off="В список" aria-pressed="true">В списке</button>' % phys.id, html)

    def test_areas_chosen_only_for_marked(self):
        """Выбранной считается только отмеченная область: плитки «Области» нет, проверяем строки программ."""
        self.program(self.a, self.phys, "Физика")
        self.program(self.a, self.econ, "Экономика")
        self.login({"economics": ("on", "manual")})
        rows = markup.program_rows(self.page().content.decode())
        self.assertEqual(sorted(rows), [(" c--conventional", True, True, "Экономика"),
                                        (" c--investigative", False, False, "Физика")])

    def dvi_program(self, passing, name="С ДВИ", direction=None):
        """Программа, где кроме русского и математики нужно творческое испытание вуза (ДВИ). EXAMS дают 160."""
        program = self.program(self.a, direction or self.design, name, passing)
        ProgramSubject.objects.create(program=program, subject=self.subjects["creative"])
        return program

    def test_dvi_counts_as_fit_and_short_caption(self):
        dvi = self.dvi_program(190)  # ЕГЭ 160, проходной 190 → за ДВИ нужно 30
        self.login(exams=EXAMS)
        response = self.page()
        self.assertEqual(fit_names(response), ["С ДВИ"])
        self.assertEqual([(p, p.item["group"]) for p in response.context["programs"]], [(dvi, "dvi")])
        # Коротко «нужно за ДВИ от 30» — подписью у числа; полный текст — в раскрытой части (под «Что сдавать»)
        self.assertContains(response, '<span>проходной 2025 · <em>нужно за ДВИ от 30</em></span>', count=1)
        summary = re.search(r"<summary.*?</summary>", response.content.decode(), re.S).group(0)
        self.assertNotIn("Нужно сдать ДВИ", summary)
        self.assertContains(response, "минимум на 30 баллов (бюджет")
        # Папки считают ДВИ как «подходит» — так же, как «подходящая программа» в профиле
        faculty = Faculty.objects.create(university=self.a, short_name="ФА", name="Факультет")
        Program.objects.filter(pk=dvi.pk).update(faculty=faculty)
        self.assertEqual(self.page().context["program_groups"][0]["fit_count"], 1)

    def test_card_tag_keeps_dvi_label(self):
        """Группа в «Моём списке» — словом в мете строки: «с ДВИ», без «от N»; сколько нужно — подписью у числа."""
        dvi = self.dvi_program(190)
        self.login(exams=EXAMS, saved=[dvi])
        response = self.client.get(reverse("profile"))
        self.assertContains(response, " · с ДВИ · ")
        self.assertContains(response, "<em>нужно за ДВИ от 30</em>", count=1)
        self.assertNotContains(response, "chance")

    def test_dvi_enough_and_impossible(self):
        self.dvi_program(150, "ЕГЭ хватает")  # одних ЕГЭ достаточно → надёжно, ДВИ на минимум
        self.dvi_program(400, "Не хватит", self.econ)
        self.login(exams=EXAMS)
        response = self.page()
        self.assertContains(response, "<em>не хватит даже с ДВИ</em>")
        self.assertEqual(fit_names(response), ["ЕГЭ хватает"])  # «не хватит» не подходит
        self.assertContains(response, "<em>запас +10 · и ДВИ</em>")

    def test_no_fit_phrase_only_when_nothing_fits(self):
        """«Пока не хватает баллов» в абзаце под названием — только если ни по одной программе ваших областей
        баллов не хватает; хватает хоть по одной — абзац говорит, по скольким."""
        self.program(self.a, self.phys, "Физика низко", LOW)
        self.login({"physics": ("on", "manual")}, exams=EXAMS)
        self.assertContains(self.page(), "Она в вашей области, по ней пока не хватает баллов.")
        self.program(self.a, self.phys, "Физика надёжно", SAFE)
        response = self.page()
        self.assertNotContains(response, "пока не хватает баллов")
        self.assertContains(response, "Обе в ваших областях, по одной из них ваших баллов хватает.")

    def test_short_reasons_in_row(self):
        unfit = self.program(self.a, self.phys, "Нужна физика", SAFE)
        ProgramSubject.objects.create(program=unfit, subject=self.subjects["physics"])
        no_scores = self.program(self.a, self.econ, "Без проходных")
        for code in ("russian", "math"):  # предметы указаны, проходных нет
            ProgramSubject.objects.create(program=no_scores, subject=self.subjects[code])
        self.login(exams=EXAMS)
        response = self.page()
        self.assertContains(response, "<span>проходной 2025 · <em>нужен ЕГЭ: Физика</em></span>")
        self.assertContains(response, "<span>нет данных</span>")
        # Короткая причина совпадает с полным текстом, «нет данных» строка уже сказала — в подробностях их нет
        self.assertNotContains(response, '<p class="pbody__problem">Нужен ЕГЭ: Физика')
        self.assertNotContains(response, 'pbody__problem">Нет проходных баллов')

    def test_study_form_only_when_not_full_time(self):
        full = self.program(self.a, self.phys, "Очная", SAFE)
        part = self.program(self.a, self.econ, "Заочная", SAFE)
        Program.objects.filter(pk=part.pk).update(study_form="part")
        programs = {p.name: p for p in self.page().context["programs"]}
        self.assertIsNone(programs["Очная"].form_note)
        self.assertEqual(programs["Заочная"].form_note, "заочная")
        self.assertTrue(full.id)

    def test_deviations_from_budget_and_last_year(self):
        """У числа всегда год и тип мест, если это не бюджет: «проходной 2025» / «проходной 2024, платное»."""
        self.program(self.a, self.phys, "Бюджет 2025", SAFE)
        paid = self.program(self.a, self.econ, "Платное 2024")
        PassingScore.objects.create(program=paid, year=2024, place_type="paid", score=SAFE,
                                    source_url="https://example.com", checked_at=date(2026, 9, 30))
        response = self.page()
        self.assertContains(response, '<span class="pscore"><b>140</b><span>проходной 2025</span></span>', count=1)
        self.assertContains(response, '<span class="pscore"><b>140</b><span>проходной 2024, только платное</span></span>', count=1)
        # Бюджета нет — «Проходной по годам» по платному, с пометкой
        self.assertContains(response, '<p class="pbody__h">Проходной по годам, платное</p>', count=1)

    def test_chart_values_in_details(self):
        program = self.program(self.a, self.phys, "С графиком", SAFE)
        for year, score in ((2023, 130), (2024, 150)):
            PassingScore.objects.create(program=program, year=year, place_type="budget", score=score,
                                        source_url="https://example.com", checked_at=date(2026, 9, 30))
        html = self.page().content.decode()
        self.assertIn("Проходной по годам", html)
        hist = re.search(r'<div class="hist">(.*?)</div></div>', html, re.S).group(1)
        # Линия 100×38 без осей и подписей, рядом годы с баллами, последний жирным
        self.assertIn('<svg viewBox="0 0 100 38" aria-hidden="true"><polyline points="', hist)
        self.assertEqual(re.findall(r"<small>(\d+)</small>(?:<b>)?(\d+)", hist),
                         [("2023", "130"), ("2024", "150"), ("2025", "140")])
        self.assertIn("<small>2025</small><b>140</b>", hist)
        self.assertNotIn("<table", html)
        self.assertNotIn("chart__value", html)
        for year in range(2018, 2023):  # 8 лет: числами — последние четыре, линия — по всем
            PassingScore.objects.create(program=program, year=year, place_type="budget", score=100 + year % 7,
                                        source_url="https://example.com", checked_at=date(2026, 9, 30))
        html = self.page().content.decode()
        hist = re.search(r'<div class="hist">(.*?)</div></div>', html, re.S).group(1)
        self.assertEqual(re.findall(r"<small>(\d+)</small>", hist), ["2022", "2023", "2024", "2025"])
        self.assertEqual(len(re.search(r'points="([^"]*)"', hist).group(1).split()), 8)

    def test_with_scores_nothing_fits(self):
        self.program(self.a, self.phys, "Физика низко", LOW)
        self.login(exams=EXAMS)
        response = self.page()
        self.assertEqual(fit_names(response), [])
        self.assertContains(response, "<em>не хватает 30</em>")  # 160 против 190 — подписью у числа
        self.assertNotContains(response, 'class="comp uni-sum"')  # областей нет — абзаца нет, число в подписи

    def test_interests_without_scores(self):
        phys = self.program(self.a, self.phys, "Физика")
        self.program(self.a, self.econ, "Экономика")
        self.login({"physics": ("on", "manual")})
        response = self.page()
        self.assertEqual(fit_names(response), ["Физика"])
        # Шансов нет — в абзаце просьба ввести баллы ссылкой на /exams/ с возвратом сюда
        self.assertContains(response, '<p class="label">Долгопрудный · 2 программы</p>')
        self.assertContains(response, '<p class="comp uni-sum">Одна из них в вашей области. '
                                      '<a href="/exams/?next=/university/a/%23programs" data-exams-open>Введите баллы</a>, чтобы увидеть шансы.</p>')
        self.assertTrue(phys.id)

    def test_faculties_closed_by_default(self):
        """Папки факультетов — оглавление: с JS закрыты (data-closed, закрывает скрипт сразу после списка), без JS открыты
        (в разметке у всех open). Подходящие тоже закрыты — решение Глеба 18.10.2026 отменило «подходящие открыты сразу»."""
        first = Faculty.objects.create(university=self.a, short_name="ФА", name="Первый", position=1)
        second = Faculty.objects.create(university=self.a, short_name="ФБ", name="Второй", position=2)
        low = self.program(self.a, self.econ, "Экономика низко", LOW)
        safe = self.program(self.a, self.phys, "Физика надёжно", SAFE)
        Program.objects.filter(pk=low.pk).update(faculty=first)
        Program.objects.filter(pk=safe.pk).update(faculty=second)
        self.login({"physics": ("on", "manual")}, exams=EXAMS)
        response = self.page()
        groups = response.context["program_groups"]
        # Подходящие — наверх: «Второй» (1 подходит) раньше «Первого», хотя position у него больше
        self.assertEqual([(g["faculty"], g["fit_count"], g["open"]) for g in groups], [(second, 1, False), (first, 0, False)])
        html = response.content.decode()
        self.assertEqual(len(re.findall(r'<details class="faculty" open data-closed>', html)), 2)  # без JS открыты
        self.assertIn("<script>document.querySelectorAll('details.faculty[data-closed]').forEach((d) => "
                      "{ d.open = false; });</script>", html)
        self.assertNotRegex(html, r'<details class="prow"[^>]*\sopen')  # строки программ закрыты всегда

    def test_faculties_order_fit_first_then_rest(self):
        """Сначала папки с подходящими (больше подходящих — выше, поровну — по алфавиту), потом остальные в прежнем
        порядке (position), «Другие программы» — последней."""
        folders = {code: Faculty.objects.create(university=self.a, short_name=code, name=f"Факультет {code}", position=i)
                   for i, code in enumerate(["А", "Б", "В", "Г"])}
        layout = [("А", self.econ, LOW), ("Б", self.phys, SAFE), ("В", self.phys, SAFE), ("В", self.phys, REAL),
                  ("Г", self.phys, SAFE), (None, self.phys, SAFE)]
        for n, (code, direction, passing) in enumerate(layout):
            program = self.program(self.a, direction, f"Программа {n}", passing)
            Program.objects.filter(pk=program.pk).update(faculty=folders.get(code))
        self.login({"physics": ("on", "manual")}, exams=EXAMS)
        groups = self.page().context["program_groups"]
        self.assertEqual([(g["faculty"].short_name if g["faculty"] else None, g["fit_count"]) for g in groups],
                         [("В", 2), ("Б", 1), ("Г", 1), ("А", 0), (None, 1)])
        self.assertEqual({g["open"] for g in groups}, {False})

    def test_single_faculty_open(self):
        """Один факультет — папка открыта сразу и с JS (data-closed нет)."""
        only = Faculty.objects.create(university=self.a, short_name="ФА", name="Единственный", position=1)
        program = self.program(self.a, self.phys, "Физика", SAFE)
        Program.objects.filter(pk=program.pk).update(faculty=only)
        response = self.page()
        self.assertEqual([g["open"] for g in response.context["program_groups"]], [True])
        self.assertContains(response, '<details class="faculty" open>')
        self.assertNotContains(response, " data-closed>")

    def test_program_link_opens_its_faculty(self):
        """Ссылка на программу (#program-<id> из подбора и профиля) — папка закрыта в разметке, её открывает tabs.js:
        строка лежит внутри своей папки, а tabs.js раскрывает всех предков-<details> якоря и докручивает к нему."""
        import pathlib
        first = Faculty.objects.create(university=self.a, short_name="ФА", name="Первый", position=1)
        second = Faculty.objects.create(university=self.a, short_name="ФБ", name="Второй", position=2)
        for name, folder in (("Физика", first), ("Экономика", second)):
            program = self.program(self.a, self.phys, name, SAFE)
            Program.objects.filter(pk=program.pk).update(faculty=folder)
        html = self.page().content.decode()
        target = Program.objects.get(name="Экономика")
        row = html.index(f'id="program-{target.id}"')
        self.assertLess(html.rindex('<details class="faculty" open data-closed>', 0, row), row)
        self.assertGreater(html.rindex("ФБ", 0, row), html.rindex("ФА", 0, row))  # строка внутри своей папки
        tabs = pathlib.Path("static/js/tabs.js").read_text()
        self.assertIn("for (let d = target.closest('details'); d; d = d.parentElement.closest('details'))", tabs)

    def test_saved_button_returns_to_row(self):
        program = self.program(self.a, self.phys, "Физика", SAFE)
        self.login(saved=[program])
        response = self.page()
        self.assertEqual(response.context["saved_ids"], {program.id})
        self.assertContains(response, f'name="next" value="/university/a/#program-{program.id}"')
        self.assertContains(response, 'class="save" aria-pressed="true"')
        self.assertContains(response, '<input type="hidden" name="on" value="0">')  # без JS — снять: человек видит «В списке»
        redirect = self.client.post(reverse("toggle_saved", args=[program.id]),
                                    {"next": f"/university/a/#program-{program.id}"})
        self.assertRedirects(redirect, f"/university/a/#program-{program.id}", fetch_redirect_response=False)

    def test_links_lead_to_program_row(self):
        program = self.program(self.a, self.phys, "Физика", SAFE)
        self.login(exams=EXAMS)
        podbor = self.client.get(reverse("podbor"))
        self.assertContains(podbor, f'href="/university/a/#program-{program.id}"')  # _program_card
        page = self.page()
        self.assertContains(page, f'id="program-{program.id}"')  # строка, на которую ведут ссылки
        self.assertNotContains(page, "uni-tile__link")  # плиток шапки больше нет
        self.assertNotContains(page, "#scores")  # вкладки «Баллы» больше нет

    def test_disclosure_by_one_mechanism(self):
        """<details> раскрывает общий fold.js (design/motion, этап 2), старого disclosure.js нет; tabs.js по-прежнему
        открывает <details> сам (d.open = true) — вне хода обёртка раскрыта, поэтому по ссылке на программу сразу."""
        import pathlib
        self.program(self.a, self.phys, "Физика", SAFE)
        html = self.page().content.decode()
        self.assertNotIn("js/disclosure.js", html)
        self.assertFalse(pathlib.Path("static/js/disclosure.js").exists())
        self.assertIn("js/fold.js", html)
        self.assertIn("const DETAILS = 'details.faculty, details.prow, details.comment__reply';", pathlib.Path("static/js/fold.js").read_text())
        self.assertIn("d = d.parentElement.closest('details')) d.open = true;", pathlib.Path("static/js/tabs.js").read_text())

    def test_no_query_per_program(self):
        """Число запросов страницы вуза не зависит от числа программ и не выросло с переделкой вкладки.

        Гость — 12, вошедший с баллами и программой в списке — 20 (из них 2 — уровни программ и вузов
        для счёта, на всю базу сразу): шанс и «В мой список» берутся из уже посчитанного профиля и программ.
        """
        saved = self.program(self.a, self.phys, "Физика", SAFE)
        for k in range(5):
            self.program(self.a, self.econ, f"Экономика {k}", REAL + k)
        with self.assertNumQueries(12):  # без запроса фигур (слоя фигур больше нет)
            self.page()
        self.login(exams=EXAMS, saved=[saved])
        with self.assertNumQueries(21):  # +1 — лимит отзывов за час (comments.over_limit), виден до набора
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
        """Понравившиеся вузы — строками как в ленте, по счёту; к строке дописано, сколько программ вуза в списке."""
        saved = self.program(self.a, self.phys, "Физика 1", SAFE)
        self.program(self.a, self.phys, "Физика 2", DREAM)
        self.program(self.b, self.econ, "Экономика", SAFE)
        self.login({"physics": ("on", "manual")}, exams=EXAMS, saved=[saved], liked=[self.b, self.a])
        response = self.client.get(reverse("profile"))
        universities = response.context["universities"]
        self.assertEqual([u.slug for u in universities], ["a", "b"])  # А по счёту выше, хоть лайкнут позже
        self.assertEqual(universities[0].recs_stats, {"in_list": 1, "suitable": 2})
        self.assertEqual(universities[1].recs_stats, {"in_list": 0, "suitable": 0})
        self.assertContains(response, '<p class="pmeta">Долгопрудный · 2 программы, <b>2</b> в ваших областях · <b>1</b> в списке</p>')
        self.assertContains(response, '<p class="pmeta">Москва · 1 программа</p>')

    def test_feed_card_has_no_stats_line(self):
        self.program(self.a, self.phys, "Физика")
        self.program(self.b, self.phys, "Физика")
        self.login(liked=[self.a])
        self.assertNotContains(self.client.get(reverse("feed")), "в списке</p>")

class ProfilePaperTests(ProfilePagesTestCase):
    """Профиль на бумаге (docs/redesign-v5/PROMPT.md, 6.8): верх с типами и вспышкой, баллы, «Мой список», новости."""

    def page(self):
        return self.client.get(reverse("profile")).content.decode()

    def test_without_test_scores_and_list(self):
        self.login()
        html = self.page()
        self.assertIn('<p class="comp prof__types">Тест ещё не пройден. <a href="/test/">Пройти тест</a></p>', html)
        self.assertIn('<p class="label">Профиль</p>', html)  # без теста подпись — только место
        self.assertNotIn("prof__flash", html)  # без типов вспышка не горит — её нет совсем
        self.assertIn('<form method="post" action="/logout/">', html)  # «Выйти» — форма POST
        self.assertIn("Баллы ещё не введены.", html)
        self.assertIn('class="exams-inline exams-inline--grid is-all" data-exams-inline', html)  # баллов нет — все предметы сразу
        self.assertNotIn('href="/exams/?next=/profile/"', html)  # вместо ссылки «Ввести» — блок на месте
        self.assertIn('<span class="label">0 программ</span>', html)
        self.assertIn("Пока пусто.", html)
        self.assertNotIn("Сохранённых программ нет.", html)  # пустой список назван один раз — над вкладками
        panel = html[html.index('id="my-programs"'):html.index('id="my-unis"')]
        self.assertNotIn("prof__empty", panel)
        self.assertIn("Понравившихся вузов нет.", html)
        self.assertNotIn("Новости ваших вузов", html)
        for gone in ('class="bar', 'class="card', "program-card", "uni-card", 'class="like'):
            self.assertNotIn(gone, html)

    def test_outdated_test(self):
        from apps.quiz.testing import make_quiz_result
        user = self.login()
        make_quiz_result(user, ["social"], [], version=1)  # только результат старого теста
        self.assertIn('<p class="comp prof__types">Тест обновился — пройдите заново. '
                      '<a href="/test/?again=1">Пройти тест</a></p>', self.page())

    def test_three_types_and_date(self):
        from apps.quiz.testing import make_quiz_result
        user = self.login()
        result = make_quiz_result(user, ["investigative", "social", "artistic"], [])
        html = self.page()
        self.assertIn('<span class="fill is-on c--investigative">Исследователь</span>, '
                      '<span class="fill is-on c--social">Социальный</span> и '
                      '<span class="fill is-on c--artistic">Творец</span>.', html)
        # Дата теста — в подписи (место + факт), серой фразы под именем нет
        self.assertIn(f'<p class="label">Профиль · тест пройден {result.created_at.day} ', html)
        self.assertNotIn("Тест пройден", html)
        self.assertIn('data-lit="investigative social artistic"', html)  # горят сразу: без data-play

    def test_scores_bonus_and_best_three(self):
        user = self.login()
        podbor_services.save_user_exams(user, {"russian": 96, "biology": 98, "chemistry": 92, "math": 74}, 5)
        html = self.page()
        block = markup.exams_inline(html)  # баллы правятся на месте — встроенным блоком, без ссылки «Изменить»
        self.assertEqual(block["main"], [("Русский язык", "96"), ("Математика (профильная)", "74"), ("Химия", "92"),
                                         ("Биология", "98"), ("Достижения", "5")])  # предметы по порядку сайта
        self.assertIn(("Физика", ""), block["extra"])  # остальные предметы — за «+ предмет»
        self.assertIn('<p class="prof__sum" data-exams-refresh="prof-sum">Лучшая сумма трёх — <span class="num">286</span>.</p>',
                      html)  # 98 + 96 + 92
        self.assertNotIn(">Изменить</a>", html[html.index('id="exams-title"'):html.index('id="list-title"')])

    def test_list_groups_always_four_extra_only_when_not_zero(self):
        safe = self.program(self.a, self.phys, "Физика надёжно", SAFE)
        dream = self.program(self.a, self.econ, "Экономика мечта", DREAM)
        unknown = self.program(self.b, self.phys, "Физика без данных")
        self.login(exams=EXAMS, saved=[safe, dream])
        html = self.page()
        self.assertIn('<span class="label">2 программы</span>', html)

        def groups_of(html):
            block = html[html.index('id="list-title"'):html.index('id="my-programs"')]
            return re.findall(r"<div><b>(\d+)</b><span>([^<]*)</span></div>", block)
        groups = groups_of(html)
        self.assertEqual(groups, [("1", "надёжно"), ("0", "реально"), ("1", "мечта"), ("0", "с ДВИ")])
        SavedProgram.objects.create(user=User.objects.get(), program=unknown)
        self.assertEqual(groups_of(self.page())[-1], ("1", "без оценки"))
        # Программы — строки подбора с группой в мете
        self.assertIn(" · надёжно · ", self.page())

    def test_news_rows_of_liked_universities(self):
        from apps.news.models import NewsItem, NewsSource
        source = NewsSource.objects.create(university=self.a, url="https://a.example.com/rss/")
        NewsItem.objects.create(source=source, university=self.a, title="День открытых дверей",
                                url="https://a.example.com/1", url_hash="1", status="published")
        self.login(liked=[self.a])
        html = self.page()
        self.assertIn("Новости ваших вузов", html)
        self.assertIn('<h3 class="uni-news__title"><a href="https://a.example.com/1" target="_blank" rel="noopener">'
                      "День открытых дверей</a></h3>", html)
        self.assertIn('<a href="/university/a/#news">А университет</a>', html)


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
        self.assertContains(response, '<span class="num">2</span> из <span class="num">3</span> подходят')
        self.assertContains(response, '<p class="label">Долгопрудный · 3 программы</p>')  # областей нет — только число
        self.assertNotContains(response, 'class="comp uni-sum"')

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
        self.assertContains(response, "<p class=\"comp uni-sum\">В ваших областях нет ни одной.</p>")
        self.assertNotContains(response, "не хватает баллов")
        # без баллов — то же
        self.client.logout()
        User.objects.all().delete()
        self.login({"physics": ("on", "manual")})
        self.assertContains(self.page(), "В ваших областях нет ни одной.")

    def test_about_tab_without_description(self):
        """Вкладка «О вузе» есть всегда; без описания в ней короткая справка, плиток шапки нет."""
        self.a.description = ""
        self.a.website = "https://a.example.com"
        self.a.save()
        response = self.page()
        self.assertContains(response, '<a href="#about">О вузе</a>')
        self.assertNotContains(response, "uni-tile__link")
        self.assertNotContains(response, "Описание пока не добавлено.")
        self.assertContains(response, f"{self.a.name}, {self.a.city}.")
        self.assertContains(response, 'class="save" target="_blank" rel="noopener">Сайт вуза ↗</a>', count=1)  # пилюля вверху
        self.assertContains(response, 'rel="noopener">Сайт вуза</a>', count=1)  # вкладка

    def test_safe_with_dvi_says_and_dvi(self):
        program = self.program(self.a, self.design, "Дизайн с ДВИ", 140)  # ЕГЭ 160 хватает, но нужно ещё ДВИ
        ProgramSubject.objects.create(program=program, subject=self.subjects["creative"])
        self.login(exams=EXAMS)
        response = self.page()
        item = response.context["programs"][0].item
        self.assertEqual((item["group"], bool(item["dvi"])), ("safe", True))
        # подпись у числа: запас и пометка
        self.assertContains(response, "<span>проходной 2025 · <em>запас +20 · и ДВИ</em></span>", count=1)

    def test_form_note_in_row(self):
        part = self.program(self.a, self.phys, "Заочная физика", SAFE)
        Program.objects.filter(pk=part.pk).update(study_form="part")
        self.login(exams=EXAMS)
        self.assertContains(self.page(), '<span class="prow__fact">заочная</span>')

    def test_margin_caption_only_with_scores(self):
        """Запас — подписью у числа только с баллами; отдельной легенды над списком нет."""
        self.program(self.a, self.phys, "Физика", SAFE)
        self.assertNotContains(self.page(), "запас")
        self.login(exams=EXAMS)
        response = self.page()
        self.assertContains(response, "<em>запас +20</em>", count=1)
        self.assertNotContains(response, "+ — запас баллов")

    def test_details_order_and_exam_sum(self):
        """Срок — в строке после уровня, перед областью; стоимость и сумма ЕГЭ — строками в раскрытой части."""
        program = self.program(self.a, self.phys, "Физика", SAFE)
        Program.objects.filter(pk=program.pk).update(department="ФН7 - Физика", duration_years=4, tuition_fee=300000)
        self.login(exams=EXAMS)
        html = self.page().content.decode()
        self.assertIn('<span class="pmeta"><span class="prow__fact">бакалавриат</span><span class="prow__fact">4 года</span>'
                      '<span class="prow__fact"><span class="a fill">Физика</span></span></span>', html)
        facts = re.findall(r"<li>(.*?)</li>", re.search(r'<ul class="pfacts">(.*?)</ul>', html, re.S).group(1))
        self.assertEqual([f.split(":")[0] for f in facts], ["Платное", "Как посчитали"])
        self.assertIn("₽ в год", facts[0])
        self.assertTrue(facts[1].endswith("= <b>160</b>"))
        self.assertNotIn("у вас", html)

    def test_years_and_paid_in_details(self):
        """Два года — те же годы с баллами и линия; платное — отдельной строкой, последним годом."""
        program = self.program(self.a, self.phys, "Физика", 253)
        for year, kind, score in [(2024, "budget", 251), (2024, "paid", 180), (2025, "paid", 190)]:
            PassingScore.objects.create(program=program, year=year, place_type=kind, score=score,
                                        source_url="https://example.com", checked_at=date(2026, 9, 30))
        PassingScore.objects.filter(program=program, year=2025, place_type="budget").update(score=255)
        html = self.page().content.decode()
        hist = re.search(r'<div class="hist">(.*?)</div></div>', html, re.S).group(1)
        self.assertIn("<div><small>2024</small>251</div>", hist)
        self.assertIn("<div><small>2025</small><b>255</b>", hist)
        self.assertIn("<polyline", hist)
        self.assertIn("<li>Платное: проходной 2025 — 190</li>", html)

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
    """Абзац под названием вуза (PROMPT 6.7, labels.uni_summary) в каждом случае один и не путается:
    Число программ — в подписи; абзац одним цветом: областей нет — абзаца нет; области есть — сколько в них
    и хватает ли баллов."""

    def page(self):
        return self.client.get(reverse("university_detail", args=["a"]))

    def summary(self, response):
        html = response.content.decode()
        if '<p class="comp uni-sum">' not in html:
            return ""
        start = html.index('<p class="comp uni-sum">')
        return re.sub(r"<[^>]+>", "", html[start:html.index("</p>", start)])

    def test_1_scores_no_interests_no_fit(self):
        self.program(self.a, self.phys, "Физика", LOW)
        self.login(exams=EXAMS)
        self.assertEqual(self.summary(self.page()), "")  # областей нет — абзаца нет

    def test_2_interests_without_such_areas(self):
        self.program(self.a, self.econ, "Экономика", LOW)  # и с баллами не проходит, но область не та
        self.login({"physics": ("on", "manual")}, exams=EXAMS)
        self.assertEqual(self.summary(self.page()), "В ваших областях нет ни одной.")
        self.client.logout()
        User.objects.all().delete()
        self.login({"physics": ("on", "manual")})  # без баллов — то же
        self.assertEqual(self.summary(self.page()), "В ваших областях нет ни одной.")

    def test_3_interest_area_present_but_scores_too_low(self):
        self.program(self.a, self.phys, "Физика", LOW)
        self.login({"physics": ("on", "manual")}, exams=EXAMS)
        self.assertEqual(self.summary(self.page()), "Она в вашей области, по ней пока не хватает баллов.")

    def test_4_scores_and_interests_match(self):
        self.program(self.a, self.phys, "Физика", SAFE)
        self.login({"physics": ("on", "manual")}, exams=EXAMS)
        response = self.page()
        self.assertEqual(fit_names(response), ["Физика"])
        self.assertEqual(self.summary(response), "Она в вашей области, по ней ваших баллов хватает.")


class ChosenStylesTests(TestCase):
    """Отметка выбранного — без света: система «градиент от точки» (--pick-*, pick-light.js, свечение точек) снята,
    цвет типа у выбранного даёт только заливка слова .fill (docs/redesign-v5/PROMPT.md, 4.2 и 4.4).
    Проверка по исходникам стилей (рендер страницы цвет не показывает)."""

    def css(self):
        import pathlib
        return {p.name: p.read_text() for p in pathlib.Path("static/css").glob("*.css")}

    def test_old_tokens_and_border_gone(self):
        for name, text in self.css().items():
            for old in ("pick-ring", "--pick-", "--row-tint", "--c-tint", "@property --pick"):
                self.assertNotIn(old, text, f"{old} в {name}")

    def test_fill_is_the_only_color_mark(self):
        """Заливка слова: граница идёт слева направо (background-position), в forced-colors текст виден."""
        components = self.css()["components.css"]
        fill = components[components.index(".fill {"):]
        fill = fill[:fill.index("}")]
        self.assertIn("background-clip: text;", fill)
        self.assertIn("100% 0 / 200% 100% no-repeat", fill)
        self.assertIn(".fill:has(input:checked) { background-position: 0 0; }", components)
        self.assertIn("@media (forced-colors: active) { .fill { background: none; color: CanvasText; } }", components)
        self.assertIn("@media (prefers-reduced-motion: reduce) { .fill { transition: none; } }", components)

    def test_no_chip_pills_left(self):
        """Пилюль-чипов с точками и рамками больше нет: области в подборе — абзац .cloud с .fill, как на главной."""
        import pathlib
        for name, text in self.css().items():
            self.assertNotIn(".chip", text, name)
        podbor = pathlib.Path("apps/podbor/templates/podbor/podbor.html").read_text()
        self.assertNotIn("chip", podbor)
        self.assertIn('<p class="cloud">', podbor)
        self.assertIn('<label class="fill{{ a.type_code|type_class }}"><input type="checkbox" class="visually-hidden"', podbor)

    def test_dot_light_script_removed(self):
        """pick-light.js (замер центра света) удалён и нигде не подключается."""
        import pathlib
        self.assertFalse(pathlib.Path("static/js/pick-light.js").exists())
        for page in ("apps/catalog/templates/catalog/university_detail.html", "templates/guide.html"):
            self.assertNotIn("js/pick-light.js", pathlib.Path(page).read_text(), page)

    def test_chosen_marked_by_ink_only(self):
        """Выбранное — без подложки: строк-списков (.list__row) и меток-чипов (.tag) больше нет вовсе,
        выбранное отмечает только заливка слова .fill."""
        for name, text in self.css().items():
            self.assertNotIn(".list__row", text, name)
            self.assertNotIn(".tag", text, name)
            self.assertNotIn(".is-chosen {", text, name)

    def test_no_glow_anywhere(self):
        css = self.css()
        for name, text in css.items():
            self.assertNotIn("box-shadow", text, name)  # ни свечения точек, ни теней
            self.assertNotIn("backdrop-filter", text, name)  # ни стекла
        self.assertNotIn("program-row__save {\n  --btn-bg", css["pages.css"])  # закладка строки не тонируется


class StoryAnimationsTests(TestCase):
    """Само по себе ничего не движется: маршрут, ленты предметов и новостей, колода и зоны шкалы убраны
    (docs/redesign-v5/PROMPT.md, раздел 5)."""

    def pages(self):
        import pathlib
        return pathlib.Path("static/css/pages.css").read_text()

    def test_route_and_story_script_removed(self):
        import pathlib
        self.assertFalse(pathlib.Path("static/js/story.js").exists())
        self.assertNotIn(".story-route", self.pages())

    def test_no_looping_animations_on_pages(self):
        pages = self.pages()
        self.assertNotIn("@keyframes", pages)
        self.assertNotIn("infinite", pages)

    def test_reel_ticker_deck_removed(self):
        pages = self.pages()
        for old in (".reel", ".ticker", ".deck", ".type-tile", ".home-stats"):
            self.assertNotIn(old, pages)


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
