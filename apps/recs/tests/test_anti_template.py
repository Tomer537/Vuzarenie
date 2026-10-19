"""Без шаблонности (ветка design/anti-template, docs/Визуальный-план-v4.md): подвал, вспышка, подписи в скобках,
«чёрное + серое» только на главной и в результате."""
import re

from django.core.cache import cache
from django.template import Context, Template
from django.urls import reverse

from apps.accounts.models import User
from apps.quiz import services as quiz_services
from apps.quiz.testing import finish_quiz, make_quiz_result

from .test_scoring import SAFE, ScoringTestCase

WORDMARK = 'class="wordmark site-footer__mark"'
SOURCE = "Проходные баллы с сайтов вузов, приём 2025"


def label(html):
    """Первая подпись в скобках на странице (p.label или h1.label), без тегов."""
    match = re.search(r'<(?:p|h1) class="label"[^>]*>(.*?)</(?:p|h1)>', html, re.S)
    return re.sub(r"<[^>]+>", "", match.group(1)).strip() if match else None


class AntiTemplateTestCase(ScoringTestCase):
    def setUp(self):
        cache.clear()  # footer_year кэшируется на час: год — из проходных этого теста
        self.program(self.a, self.phys, "Физика", SAFE)

    def login(self):
        user = User.objects.create_user(email="u@example.com", password="pass12345!")
        self.client.force_login(user)
        return user

    def get(self, name, *args):
        return self.client.get(reverse(name, args=args)).content.decode()


class FooterTests(AntiTemplateTestCase):
    def test_wordmark_only_on_home(self):
        self.assertIn(WORDMARK, self.get("home"))
        self.assertIn('data-lit="realistic investigative artistic social enterprising conventional"', self.get("home"))
        finish_quiz(self.client, ["investigative"], [])
        pages = {name: self.get(name) for name in ("podbor", "feed", "guide", "about", "quiz_result", "login")}
        pages["university"] = self.get("university_detail", "a")
        pages["404"] = self.client.get("/нет-такой-страницы/").content.decode()
        self.login()
        pages["profile"] = self.get("profile")
        pages["settings"] = self.get("profile_edit")
        for name, html in pages.items():
            with self.subTest(name):
                self.assertNotIn(WORDMARK, html)
                self.assertIn(SOURCE, html)  # строка ссылок и источник — везде
                self.assertIn('<footer class="site-footer">', html)


class LabelTests(AntiTemplateTestCase):
    """Подпись в скобках — место и один факт, не повторяет заголовок."""

    def test_podbor_and_feed_admission_year(self):
        podbor = self.get("podbor")
        self.assertIn('<h1 class="label" id="podbor-title">Подбор · приём 2025</h1>', podbor)  # h1 остался
        self.assertEqual(label(self.get("feed")), "Вузы · приём 2025")

    def test_profile_date_or_place(self):
        user = self.login()
        self.assertEqual(label(self.get("profile")), "Профиль")  # без теста — только место
        result = make_quiz_result(user, ["investigative"], [])
        html = self.get("profile")
        day = Template('{{ d|date:"j E" }}').render(Context({"d": result.created_at}))
        self.assertEqual(label(html), f"Профиль · тест пройден {day}")
        self.assertNotIn("Тест пройден", html)  # серой фразы под именем нет
        self.assertNotIn('<span class="g">', html)

    def test_result_date(self):
        user = self.login()
        make_quiz_result(user, ["investigative"], [])
        self.assertRegex(label(self.get("quiz_result")), r"^Результат теста · \d{1,2} \w+$")

    def test_guest_result_date_from_session(self):
        finish_quiz(self.client, ["investigative"], [])
        self.assertEqual(label(self.get("quiz_result")), "Результат теста")  # старая сессия без даты
        session = self.client.session
        session[quiz_services.RESULT_DATE_KEY] = "2026-10-18T12:00:00+03:00"
        session.save()
        self.assertEqual(label(self.get("quiz_result")), "Результат теста · 18 октября")

    def test_university_city_and_programs(self):
        self.assertIn('<p class="label">Долгопрудный · 1 программа</p>', self.get("university_detail", "a"))
        self.program(self.a, self.phys, "Физика 2", SAFE)
        self.assertIn('<p class="label">Долгопрудный · 2 программы</p>', self.get("university_detail", "a"))
        for i in range(3):
            self.program(self.a, self.phys, f"Физика {i + 3}", SAFE)
        html = self.get("university_detail", "a")
        self.assertIn('<p class="label">Долгопрудный · 5 программ</p>', html)
        self.assertNotIn("Пять программ.", html)  # отдельной строки с числом под названием нет
        self.assertIn('<p class="label">Москва</p>', self.get("university_detail", "b"))  # программ нет — только город

    def test_university_paragraph_main_words_one_colour(self):
        """Слова абзаца — дословно как на main (labels.uni_summary rest), только без числа в начале и без серого."""
        from apps.podbor.services import save_user_exams
        from apps.recs.store import UserStore

        from .test_scoring import EXAMS
        self.program(self.a, self.econ, "Экономика", SAFE)
        user = self.login()
        UserStore(user).set("physics", "on", "manual")
        save_user_exams(user, EXAMS["scores"], 0)
        html = self.get("university_detail", "a")
        self.assertIn('<p class="label">Долгопрудный · 2 программы</p>', html)
        self.assertIn('<p class="comp uni-sum">Одна из них в вашей области, по ней ваших баллов хватает.</p>', html)
        self.assertNotIn("Две программы.", html)

    def test_plural_programs(self):
        render = lambda n: Template('{% load recs_tags %}{{ n }} {{ n|plural:"программа,программы,программ" }}').render(
            Context({"n": n}))
        self.assertEqual([render(n) for n in (1, 2, 5, 21, 126)],
                         ["1 программа", "2 программы", "5 программ", "21 программа", "126 программ"])

    def test_guide_steps_of_five(self):
        html = self.get("guide")
        self.assertEqual(re.findall(r'<p class="label">(Шаг \d из 5)</p>', html), [f"Шаг {n} из 5" for n in range(1, 6)])


class GreyContinuationTests(AntiTemplateTestCase):
    """«Чёрная фраза + серое продолжение» — только во вводном абзаце главной и в результате теста."""

    def test_only_home_and_result(self):
        self.assertIn('<span class="g">', self.get("home"))
        finish_quiz(self.client, ["investigative"], [])
        self.assertIn('<span class="g">', self.get("quiz_result"))
        self.client.logout()
        user = self.login()
        make_quiz_result(user, ["investigative"], [])
        for name, html in {"profile": self.get("profile"), "university": self.get("university_detail", "a"),
                           "guide": self.get("guide"), "podbor": self.get("podbor"), "feed": self.get("feed")}.items():
            with self.subTest(name):
                self.assertNotIn('<span class="g">', html)


class GuideTests(AntiTemplateTestCase):
    """«Как это работает» — как на main (решение 19.10.2026): главы h2.big с абзацем .comp, отступы прежние; из правок
    остались подписи «[ Шаг N из 5 ]» и нет полосы с числами базы."""

    def test_as_on_main_without_strip(self):
        import pathlib
        html = self.get("guide")
        self.assertEqual(html.count('<section class="chap" id="step-'), 5)
        self.assertEqual(html.count('<h2 class="big" id="step-'), 5)
        self.assertNotIn("chap__sub", html)
        self.assertIn('<h3 class="block__title" id="groups-title">Как устроены группы</h3>', html)
        self.assertIn('<p class="comp">Подойдут и примерные баллы: их можно изменить позже. Они сохранятся в этом '
                      'браузере, а после регистрации — в профиле.</p>', html)
        self.assertNotIn("в базе", html)
        css = pathlib.Path("static/css/pages.css").read_text()
        self.assertIn(".chap { margin-top: 120px;", css)
        self.assertNotIn(".chap__sub", css)


class ResultGroupsTests(AntiTemplateTestCase):
    """Результат теста без процентов: «Сильнее всего / Тоже заметно / Меньше» (apps.quiz.services.type_groups)."""

    SCORES = {"investigative": 75, "realistic": 73, "conventional": 54, "enterprising": 45, "social": 30, "artistic": 22}

    def groups(self, scores, top):
        from types import SimpleNamespace
        types = sorted((SimpleNamespace(code=c, score=s) for c, s in scores.items()), key=lambda t: -t.score)
        by = {t.code: t for t in types}
        return {g["code"]: [t.code for t in g["types"]] for g in quiz_services.type_groups(types, [by[c] for c in top])}

    def test_clear_result_groups(self):
        # Граница «Тоже заметно»: посередине между слабейшим сильным (73) и слабейшим из всех (22) — 47.5
        self.assertEqual(self.groups(self.SCORES, ["investigative", "realistic"]), {
            "strong": ["investigative", "realistic"],
            "noticeable": ["conventional"],
            "less": ["enterprising", "social", "artistic"],
        })

    def test_on_the_border_is_less(self):
        scores = {**self.SCORES, "enterprising": 47.5}
        self.assertEqual(self.groups(scores, ["investigative", "realistic"])["less"][0], "enterprising")

    def test_empty_group_not_shown(self):
        flat = dict.fromkeys(self.SCORES, 50) | {"investigative": 80}
        self.assertEqual(list(self.groups(flat, ["investigative"])), ["strong", "less"])  # «Тоже заметно» пустая
        self.assertEqual(self.groups(flat, []), {})  # сильных нет — групп нет

    def test_page_without_percents(self):
        user = self.login()
        make_quiz_result(user, ["investigative", "realistic"], [], confidence="mixed", scores=self.SCORES)
        html = self.get("quiz_result")
        main = html[html.index('class="result__main"'):html.index('class="result-areas"')]
        self.assertNotRegex(main, r"\d\s*%")  # ни в тексте, ни в aria
        self.assertNotIn("types__pct", html)
        self.assertIn('<dl class="type-groups" aria-label="Все типы интересов">', main)
        self.assertIn('<dt>Сильнее всего</dt><dd><span class="fill c--investigative is-on">Исследователь</span>, '
                      '<span class="fill c--realistic is-on">Практик</span></dd>', main)
        self.assertIn('<dt>Тоже заметно</dt><dd><span class="fill c--conventional">Организатор</span></dd>', main)
        self.assertIn('<dt>Меньше</dt><dd><span class="fill c--enterprising">Предприниматель</span>, '
                      '<span class="fill c--social">Социальный</span>, <span class="fill c--artistic">Творец</span></dd>', main)
        self.assertIn("Результат неоднозначный: это подсказка, с чего начать поиск.", main)  # по старому условию (mixed)
        self.assertNotIn("почти поровну", html)

    def test_unclear_result_has_no_groups(self):
        user = self.login()
        make_quiz_result(user, [], [], confidence="unclear", scores=self.SCORES)
        html = self.get("quiz_result")
        self.assertIn("Не удалось определить тип интересов", html)
        self.assertNotIn("type-groups", html)
        self.assertNotRegex(html[html.index('class="result__main"'):html.index('class="result-areas"')], r"\d\s*%")

    def test_profile_shows_no_percents(self):
        user = self.login()
        make_quiz_result(user, ["investigative", "realistic"], [], scores=self.SCORES)
        main = self.get("profile")
        main = main[main.index('<main'):main.index('</main>')]
        self.assertNotRegex(main, r"\b\d{1,3}\s*%")


class BudgetAndPaidTests(AntiTemplateTestCase):
    """«Бюджет и платное» (этап 4.1): группу определяет бюджет, шанс на платное — фактом в строке; недостижимый бюджет
    при достижимом платном — в группы не попадает, его число — тихой строкой. Одно правило: podbor.services.evaluate."""

    def setUp(self):
        cache.clear()

    def paid(self, program, score, year=2025):
        from datetime import date

        from apps.scores.models import PassingScore
        PassingScore.objects.create(program=program, year=year, place_type="paid", score=score,
                                    source_url="https://example.com", checked_at=date(2026, 9, 30))
        return program

    def user_with_exams(self, saved=()):
        from apps.podbor.models import SavedProgram
        from apps.podbor.services import save_user_exams

        from .test_scoring import EXAMS
        user = self.login()
        save_user_exams(user, EXAMS["scores"], 0)  # сумма 160
        for program in saved:
            SavedProgram.objects.create(user=user, program=program)
        return user

    def test_group_by_budget_paid_as_fact(self):
        from .test_scoring import REAL
        both = self.paid(self.program(self.a, self.phys, "Физика", REAL), SAFE)  # бюджет +5 (реально), платное +20
        self.user_with_exams(saved=[both])
        podbor = self.client.get(reverse("podbor"))
        groups = {g["code"]: [i["program"].name for i in g["items"]] for g in podbor.context["result"]["groups"]}
        self.assertEqual((groups["safe"], groups["real"]), ([], ["Физика"]))  # раньше было бы «Надёжно» по платному
        line = '<span>проходной 2025 · <em>запас +5</em> · платное: надёжно</span>'
        self.assertContains(podbor, line, count=1)
        # Та же группа и та же строка — на странице вуза, в «Моём списке» и в шаге 3 гайда
        self.assertContains(self.client.get(reverse("university_detail", args=["a"])), line, count=1)
        profile = self.client.get(reverse("profile"))
        self.assertContains(profile, " · реально · ")
        self.assertContains(profile, line, count=1)
        guide = self.client.get(reverse("guide")).context["summary"]["counts"]
        self.assertEqual((guide["safe"], guide["real"]), (0, 1))

    def test_unreachable_budget_reachable_paid_counted_not_grouped(self):
        from .test_scoring import LOW
        self.paid(self.program(self.a, self.phys, "Физика", LOW), SAFE)  # бюджет −30 (ниже «Мечты»), платное +20
        self.user_with_exams()
        response = self.client.get(reverse("podbor"))
        result = response.context["result"]
        self.assertEqual(sum(len(g["items"]) for g in result["groups"]), 0)
        self.assertEqual(result["paid_only_count"], 1)
        html = response.content.decode()
        self.assertIn('<p class="results__paid">Ещё 1 программа доступна только <a href="', html)
        link = re.search(r'<p class="results__paid">.*?<a href="([^"]+)" data-live-choose="place:paid"', html).group(1)
        self.assertIn("place=paid", link)
        self.assertIn("only_areas=on", link)
        # Ссылка без JS — те же фильтры с «Только платное»: программа в «Надёжно», у числа «платное»
        paid_only = self.client.get(link.replace("&amp;", "&"))
        safe = next(g for g in paid_only.context["result"]["groups"] if g["code"] == "safe")
        self.assertEqual([i["program"].name for i in safe["items"]], ["Физика"])
        self.assertContains(paid_only, "<span>проходной 2025, платное · <em>запас +20</em></span>")
        self.assertNotContains(paid_only, 'class="results__paid"')  # в «Только платное» строки нет

    def test_unreachable_budget_stays_on_university_page_and_in_list(self):
        """Из групп подбора такая программа уходит, но в «Моём списке» и на странице вуза не пропадает никогда:
        оценка по бюджету как есть и факт «платное: …» в строке."""
        from .test_scoring import LOW
        program = self.paid(self.program(self.a, self.phys, "Физика", LOW), SAFE)
        self.user_with_exams(saved=[program])
        line = '<span>проходной 2025 · <em>не хватает 30</em> · платное: надёжно</span>'
        uni = self.client.get(reverse("university_detail", args=["a"]))
        self.assertContains(uni, f'id="program-{program.id}"')
        self.assertContains(uni, line, count=1)
        profile = self.client.get(reverse("profile"))
        self.assertContains(profile, f'#program-{program.id}"')
        self.assertContains(profile, line, count=1)

    def test_no_quiet_line_when_zero(self):
        from .test_scoring import REAL
        self.paid(self.program(self.a, self.phys, "Физика", REAL), SAFE)
        self.user_with_exams()
        response = self.client.get(reverse("podbor"))
        self.assertEqual(response.context["result"]["paid_only_count"], 0)
        self.assertNotContains(response, 'class="results__paid"')

    def test_only_paid_program(self):
        from apps.scores.models import ProgramSubject
        program = self.paid(self.program(self.a, self.phys, "Физика"), SAFE)  # бюджетных мест нет совсем
        for code in ("russian", "math"):
            ProgramSubject.objects.create(program=program, subject=self.subjects[code])
        self.user_with_exams()
        response = self.client.get(reverse("podbor"))
        safe = next(g for g in response.context["result"]["groups"] if g["code"] == "safe")
        self.assertEqual([i["program"].id for i in safe["items"]], [program.id])
        self.assertContains(response, "<span>проходной 2025, только платное · <em>запас +20</em></span>")

    def test_budget_only_and_paid_only_unchanged(self):
        from apps.podbor import services
        from apps.quiz import services as qs

        from .test_scoring import EXAMS, LOW
        program = self.paid(self.program(self.a, self.phys, "Физика", LOW), SAFE)
        program = services.programs_queryset().get(pk=program.pk)
        budget = services.evaluate(program, EXAMS, qs.all_areas(), "budget")
        paid = services.evaluate(program, EXAMS, qs.all_areas(), "paid")
        self.assertEqual((budget["group"], budget["paid_chance"]), ("low", None))
        self.assertEqual((paid["group"], paid["place"]["place_type"], paid["only_paid"]), ("safe", "paid", False))


class AreasFromAddressTests(AntiTemplateTestCase):
    """?areas= в адресе всегда сужает выдачу (этап 4.2): фраза и список совпадают; старые ссылки с only_areas — тоже."""

    def test_areas_without_only_areas_narrow(self):
        self.program(self.b, self.econ, "Экономика", SAFE)
        for query in ("?areas=physics", "?areas=physics&only_areas=on"):
            with self.subTest(query):
                response = self.client.get(reverse("podbor") + query)
                names = {i["program"].name for g in response.context["result"]["groups"] for i in g["items"]}
                names |= {i["program"].name for i in response.context["result"]["unknown"]}
                self.assertEqual(names, {"Физика"})
                self.assertEqual(response.context["sentence_areas"], "физике")  # фраза: «по физике»
