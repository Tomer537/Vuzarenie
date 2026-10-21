"""Тесты подбора: python manage.py test apps.podbor"""
import io
import json
import tempfile
from datetime import date
from pathlib import Path

from django.contrib.sessions.backends.db import SessionStore as DjangoSession
from django.core.management import call_command
from django.test import TestCase
from django.urls import reverse

from apps.accounts.models import User
from apps.catalog.models import Direction, Program, University
from apps.quiz import services as quiz_services
from apps.recs.profile import UserContext, build_profile
from apps.recs.store import SessionStore
from apps.scores.models import PassingScore, ProgramSubject, Subject

from . import services
from .models import ExamScore, SavedProgram


def exams(**scores):
    bonus = scores.pop("bonus", 0)
    return {"scores": scores, "bonus": bonus, "is_estimate": True}


def profile(exam_scores, interests=()):
    """Профиль интересов гостя: баллы и области, отмеченные вручную."""
    store = SessionStore(DjangoSession())
    for code in interests:
        store.set(code, "on", "manual")
    return build_profile(store, UserContext(exams=exam_scores, areas=quiz_services.all_areas()))


class PodborTestCase(TestCase):
    fixtures = ["quiz", "subjects"]

    @classmethod
    def setUpTestData(cls):
        cls.uni = University.objects.create(name="Тестовый университет", short_name="ТУ", slug="tu", city="Москва")
        cls.uni2 = University.objects.create(name="Второй", slug="second", city="Казань")
        cls.it = Direction.objects.create(code="09.03.04", name="Программная инженерия")
        cls.law = Direction.objects.create(code="40.03.01", name="Юриспруденция")
        cls.prog = Program.objects.create(university=cls.uni, direction=cls.it, name="Разработка ПО", tuition_fee=400000)
        cls.law_prog = Program.objects.create(university=cls.uni2, direction=cls.law, name="Право", tuition_fee=200000)

        s = {x.code: x for x in Subject.objects.all()}
        cls.s = s
        ProgramSubject.objects.create(program=cls.prog, subject=s["russian"], min_score=40)
        ProgramSubject.objects.create(program=cls.prog, subject=s["math"], min_score=40)
        ProgramSubject.objects.create(program=cls.prog, subject=s["informatics"], choice_group=1)
        ProgramSubject.objects.create(program=cls.prog, subject=s["physics"], choice_group=1)
        for ps in ("russian", "social", "history"):
            ProgramSubject.objects.create(program=cls.law_prog, subject=s[ps])

        def score(program, year, kind, value, places=None):
            PassingScore.objects.create(
                program=program, year=year, place_type=kind, score=value, places=places,
                source_url="https://example.com", checked_at=date(2026, 9, 30),
            )
        score(cls.prog, 2023, "budget", 250, 30)
        score(cls.prog, 2024, "budget", 255, 30)
        score(cls.prog, 2025, "budget", 262, 28)
        score(cls.prog, 2025, "paid", 200)
        score(cls.law_prog, 2025, "budget", 270, 10)

    def program(self, program):
        return services.programs_queryset().get(pk=program.pk)


class ExamTotalTests(PodborTestCase):
    def test_best_of_choice_group_and_bonus(self):
        r = services.exam_total(list(self.program(self.prog).subjects.all()),
                                exams(russian=90, math=80, physics=70, informatics=85, bonus=5))
        self.assertEqual(r["status"], "ok")
        self.assertEqual(r["total"], 90 + 80 + 85 + 5)

    def test_exam_parts_add_up_to_total(self):
        # Обязательные русский и математика + лучший из «физика или информатика» + достижения
        item = services.evaluate(self.program(self.prog), exams(russian=90, math=80, physics=70, informatics=85, bonus=5))
        names = [p["name"] for p in item["exam_parts"]]
        self.assertEqual(names, ["русский язык", "математика (профильная)", "информатика"])  # физика не вошла
        self.assertEqual(sum(p["score"] for p in item["exam_parts"]) + item["bonus"], item["total"])
        self.assertEqual(item["bonus"], 5)

    def test_no_exam_parts_without_sum(self):
        item = services.evaluate(self.program(self.prog), exams(russian=90))  # нет математики
        self.assertEqual((item["exam_parts"], item["bonus"]), ([], 0))
        self.assertIsNone(item["total"])

    def test_missing_required_subject(self):
        r = services.exam_total(list(self.program(self.prog).subjects.all()), exams(russian=90, physics=70))
        self.assertEqual(r["status"], "unfit")
        self.assertIn("Математика", r["problem"])

    def test_below_minimum(self):
        r = services.exam_total(list(self.program(self.prog).subjects.all()),
                                exams(russian=90, math=30, physics=70))
        self.assertEqual(r["status"], "unfit")
        self.assertIn("ниже минимума", r["problem"])

    def test_no_choice_group_subject(self):
        r = services.exam_total(list(self.program(self.prog).subjects.all()), exams(russian=90, math=80))
        self.assertEqual(r["status"], "unfit")
        self.assertIn("один из", r["problem"])

    def test_no_subjects_known(self):
        r = services.exam_total([], exams(russian=90))
        self.assertEqual(r["status"], "unknown")
        self.assertEqual(r["short"], "Предметы не указаны")

    def test_short_reason_from_data(self):
        """item["short"] — причина одной короткой строкой, собранная из предметов, а не обрезкой problem."""
        subjects = list(self.program(self.prog).subjects.all())
        missing = services.exam_total(subjects, exams(russian=90, physics=70))
        self.assertEqual(missing["short"], "Нужен ЕГЭ: Математика (профильная)")
        below = services.exam_total(subjects, exams(russian=90, math=30, physics=70))
        self.assertRegex(below["short"], r"^Математика \(профильная\): ниже минимума \d+$")
        self.assertLess(len(below["short"]), len(below["problem"]))
        choice = services.exam_total(subjects, exams(russian=90, math=80))
        self.assertEqual(choice["short"], "Нужен ЕГЭ: Физика или информатика")
        self.assertIsNone(services.exam_total(subjects, exams(russian=90, math=80, physics=70))["short"])
        item = services.evaluate(self.program(self.prog), exams(russian=90, math=80))
        self.assertEqual((item["group"], item["short"]), ("unfit", "Нужен ЕГЭ: Физика или информатика"))

    def test_university_exam_makes_unknown(self):
        ProgramSubject.objects.create(program=self.law_prog, subject=self.s["creative"])
        r = services.exam_total(list(self.program(self.law_prog).subjects.all()),
                                exams(russian=90, social=80, history=70))
        self.assertEqual(r["status"], "unknown")
        self.assertEqual(r["total"], 240)


class GroupTests(PodborTestCase):
    def test_margins(self):
        self.assertEqual(services.group_for(10), "safe")
        self.assertEqual(services.group_for(9), "real")
        self.assertEqual(services.group_for(-5), "real")
        self.assertEqual(services.group_for(-6), "dream")
        self.assertEqual(services.group_for(-20), "dream")
        self.assertEqual(services.group_for(-21), "low")
        self.assertEqual(services.group_for(None), "unknown")

    def test_trend(self):
        info = services.place_info(list(self.prog.scores.all()), "budget")
        self.assertEqual((info["year"], info["score"], info["trend"], info["trend_years"]), (2025, 262, 12, 2))

    EXAM = dict(russian=90, math=80, informatics=85)  # сумма 255

    def test_any_place_budget_first_when_reachable(self):
        # 255: бюджет 262 → −7 (мечта), платное 200 → +55 (надёжно): бюджет достижим — он и выбран
        item = services.evaluate(self.program(self.prog), exams(**self.EXAM))
        self.assertEqual((item["group"], item["place"]["place_type"], item["diff"]), ("dream", "budget", -7))
        self.assertEqual(item["place"]["score"], 262)

    def test_any_place_budget_decides_even_unreachable(self):
        """«Бюджет и платное»: есть бюджетный проходной — группа по бюджету, даже недостижимому; платное — фактом."""
        PassingScore.objects.filter(program=self.prog, place_type="budget").update(score=300)  # 255 − 300: low
        item = services.evaluate(self.program(self.prog), exams(**self.EXAM))
        self.assertEqual((item["group"], item["place"]["place_type"]), ("low", "budget"))
        self.assertEqual((item["paid_chance"], item["paid_chance_word"], item["only_paid"]), ("safe", "надёжно", False))

    def test_any_place_paid_without_budget(self):
        PassingScore.objects.filter(program=self.prog, place_type="budget").delete()
        item = services.evaluate(self.program(self.prog), exams(**self.EXAM))
        self.assertEqual((item["group"], item["place"]["place_type"]), ("safe", "paid"))
        self.assertTrue(item["only_paid"])  # бюджетных мест нет совсем — «только платное»
        self.assertIsNone(item["paid_chance"])

    def test_paid_place_is_paid(self):
        item = services.evaluate(self.program(self.prog), exams(**self.EXAM), place="paid")
        self.assertEqual((item["group"], item["place"]["place_type"]), ("safe", "paid"))

    def test_budget_only(self):
        item = services.evaluate(self.program(self.prog), exams(russian=90, math=80, informatics=85), place="budget")
        self.assertEqual(item["group"], "dream")
        self.assertIn("Проходной вырос на 12 за 2 года", item["reasons"])
        # notes — без сравнения с проходным, problem и города
        self.assertIn("Проходной вырос на 12 за 2 года", item["notes"])
        self.assertNotIn("Москва", item["notes"])
        self.assertFalse(any("против проходного" in n for n in item["notes"]))

    def test_max_fee_drops_paid(self):
        item = services.evaluate(self.program(self.prog), exams(russian=90, math=80, informatics=85), max_fee=300000)
        self.assertEqual(item["place"]["place_type"], "budget")
        self.assertTrue(item["over_budget"])


class DviTests(PodborTestCase):
    """ДВИ: шанс не считаем, но пишем, на сколько нужно сдать испытание вуза."""

    def law_with_dvi(self, min_score=None):
        ProgramSubject.objects.create(program=self.law_prog, subject=self.s["creative"], min_score=min_score)
        return self.program(self.law_prog)

    def test_need_score(self):
        # ЕГЭ 90+80+70 = 240, проходной бюджета 270 → за ДВИ нужно 30
        item = services.evaluate(self.law_with_dvi(), exams(russian=90, social=80, history=70))
        self.assertEqual(item["group"], "dvi")
        self.assertEqual(item["dvi"]["need"], 30)
        self.assertEqual(item["place"]["place_type"], "budget")
        self.assertIn("минимум на 30 баллов", item["problem"])
        self.assertIsNone(item["short"])  # в списке вместо причины «С ДВИ · от 30» (item["dvi"])

    def test_minimum_of_university(self):
        # ЕГЭ 280 уже выше проходного 270 → хватает минимума вуза за ДВИ
        item = services.evaluate(self.law_with_dvi(min_score=50), exams(russian=100, social=100, history=80))
        self.assertTrue(item["dvi"]["enough"])
        self.assertEqual(item["group"], "safe")  # одних ЕГЭ хватает → надёжно
        self.assertEqual(item["diff"], 10)       # 280 − 270
        self.assertEqual(item["dvi"]["need"], 50)
        self.assertIn("на минимум вуза — 50", item["problem"])

    def test_impossible(self):
        # 40+40+40 = 120, до 270 не хватает 150 — больше 100 за одно ДВИ
        item = services.evaluate(self.law_with_dvi(), exams(russian=40, social=40, history=40))
        self.assertFalse(item["dvi"]["possible"])
        self.assertEqual(item["group"], "low")  # в подборе не показываем, как «не хватает много»
        self.assertIn("не хватит", item["problem"])

    def test_no_passing_scores(self):
        ProgramSubject.objects.create(program=self.prog, subject=self.s["creative"])
        PassingScore.objects.filter(program=self.prog).delete()
        item = services.evaluate(self.program(self.prog), exams(russian=90, math=80, informatics=85))
        self.assertIsNone(item["dvi"])
        self.assertEqual(item["group"], "unknown")
        self.assertIn("испытание вуза", item["problem"])
        self.assertEqual(item["short"], "Нет проходных")


class DviReserveTests(PodborTestCase):
    """Запас на рост проходного: растёт каждый год — целимся выше, иначе — по прошлому году."""

    def setUp(self):
        ProgramSubject.objects.create(program=self.prog, subject=self.s["creative"])

    def test_rising_adds_reserve(self):
        # бюджет 250 → 255 → 262: растёт, средний рост (262−250)/2 = 6 → цель 268; ЕГЭ 90+80+85 = 255
        item = services.evaluate(self.program(self.prog), exams(russian=90, math=80, informatics=85), place="budget")
        self.assertEqual(item["dvi"]["reserve"], 6)
        self.assertEqual(item["dvi"]["need"], 13)
        self.assertIn("запаса", item["problem"])

    def test_falling_uses_last_year(self):
        PassingScore.objects.filter(program=self.prog, year=2025, place_type="budget").update(score=240)
        item = services.evaluate(self.program(self.prog), exams(russian=90, math=50, informatics=60), place="budget")
        self.assertEqual(item["dvi"]["reserve"], 0)
        self.assertEqual(item["dvi"]["need"], 40)  # 240 − 200
        self.assertNotIn("запаса", item["problem"])


class PodborTests(PodborTestCase):
    def test_groups_and_filters(self):
        # interest_match теперь из профиля: IT отмечено в «Моих интересах», право — нет
        e = profile(exams(russian=95, math=90, informatics=90, social=90, history=90), interests=["it"])
        result = services.podbor(e, area_codes=["it"], place="budget")
        safe = [i["program"] for i in result["groups"][0]["items"]]
        real = [i["program"] for i in result["groups"][1]["items"]]
        self.assertEqual(safe, [self.prog])      # 275 против 262 → +13
        self.assertEqual(real, [self.law_prog])  # 275 против 270 → +5
        self.assertTrue(result["groups"][0]["items"][0]["interest_match"])
        self.assertFalse(result["groups"][1]["items"][0]["interest_match"])
        self.assertEqual(result["groups"][0]["items"][0]["notes"][0], "Отмечено вами")

        only_kazan = services.podbor(e, city="Казань")
        self.assertEqual(only_kazan["total"], 1)

        only_it = services.podbor(e, area_codes=["it"], only_areas=True)
        self.assertEqual(only_it["total"], 1)

    def test_toggle_saved_fetch_returns_json(self):
        user = User.objects.create_user(email="save@example.com", password="pass12345")
        self.client.force_login(user)
        url = reverse("toggle_saved", args=[self.prog.pk])
        self.assertEqual(self.client.post(url, HTTP_X_REQUESTED_WITH="fetch").json(), {"liked": True})
        self.assertEqual(self.client.post(url, HTTP_X_REQUESTED_WITH="fetch").json(), {"liked": False})
        self.assertEqual(self.client.post(url).status_code, 302)

    def test_toggle_saved_on_sets_the_wanted_state(self):
        user = User.objects.create_user(email="save-on@example.com", password="pass12345")
        self.client.force_login(user)
        url = reverse("toggle_saved", args=[self.prog.pk])
        for on, liked in (("1", True), ("1", True), ("0", False), ("0", False)):
            self.assertEqual(self.client.post(url, {"on": on}, HTTP_X_REQUESTED_WITH="fetch").json(), {"liked": liked}, on)
            self.assertEqual(SavedProgram.objects.filter(user=user, program=self.prog).exists(), liked, on)

    def test_universities_filter(self):
        e = profile(exams(russian=95, math=90, informatics=90, social=90, history=90))
        self.assertEqual(services.podbor(e)["total"], 2)  # ничего не выбрано — все вузы
        self.assertEqual(services.podbor(e, uni_slugs=["tu"])["total"], 1)
        self.assertEqual(services.podbor(e, uni_slugs=["tu", "second"])["total"], 2)

    def test_universities_filter_page(self):
        response = self.client.get(reverse("podbor") + "?unis=second")
        self.assertEqual(response.context["result"]["total"], 1)
        self.assertEqual(response.context["selected_unis"], ["second"])
        self.assertContains(response, 'data-search="ту тестовый университет москва"')

    def test_without_exams_everything_unknown(self):
        result = services.podbor(profile(services.empty_exams()))
        self.assertFalse(result["has_exams"])
        self.assertEqual(result["unknown_count"], 2)

    def test_list_summary_hints(self):
        items = [{"group": "dream", "university": self.uni}, {"group": "real", "university": self.uni}]
        summary = services.list_summary(items)
        self.assertEqual(summary["counts"]["dream"], 1)
        self.assertIn("Нет программ в группе «Надёжно». Добавьте вариант с запасом баллов относительно проходного прошлого года.", summary["hints"])


def markup_exams(html):
    from apps.recs.tests import markup
    return markup.exams_inline(html)


class ViewTests(PodborTestCase):
    def post_exams(self):
        return self.client.post(reverse("exams"), {
            "subject_russian": 90, "subject_math": 80, "subject_informatics": 85, "bonus": 3, "is_estimate": "on",
        })

    def test_guest_exams_in_session_then_moved_on_login(self):
        self.assertRedirects(self.post_exams(), reverse("podbor"))
        self.assertEqual(self.client.session[services.EXAMS_SESSION_KEY]["scores"]["math"], 80)

        user = User.objects.create_user(email="a@a.ru", password="pass12345!")
        self.client.post(reverse("login"), {"username": "a@a.ru", "password": "pass12345!"})
        self.assertEqual(ExamScore.objects.filter(user=user).count(), 3)
        user.refresh_from_db()
        self.assertEqual(user.bonus_points, 3)

    def test_guide_summary_after_exams(self):
        self.assertIsNone(self.client.get(reverse("guide")).context["summary"])
        self.post_exams()
        response = self.client.get(reverse("guide"))
        summary = response.context["summary"]
        self.assertGreaterEqual(summary["counts"]["total"], 1)
        self.assertContains(response, "Ваш результат")  # в главе «Подбор» вместо описания групп
        main = response.content.decode().split('<main', 1)[1].split('</main>', 1)[0]
        # Баллы вводятся в шаге 1 тем же встроенным блоком (решение Глеба, этап 3а): блок один, кнопок «Изменить баллы» нет
        self.assertEqual(main.count('<form method="post" action="/exams/" class="exams-inline'), 1)
        self.assertLess(main.index('id="step-points"'), main.index('class="exams-inline'))
        for gone in ("Изменить баллы", "Обновить баллы", ">Ввести баллы<"):
            self.assertNotIn(gone, main)
        self.assertIn('<a href="/exams/" data-exams-open>баллы ЕГЭ в шаге 1</a>', main)
        self.assertIn('data-exams-refresh="guide-list"', main)  # «Ваш результат» обновляется после сохранения

    def test_sentence_shows_best_three_and_exams_line(self):
        """Фраза подбора: «для суммы 255» — три лучших результата без достижений (не сумма всех предметов);
        в панели баллов — предметы строкой. «Как посчитали» в подборе не показываем (PROMPT 6.5)."""
        self.post_exams()  # русский 90, математика 80, информатика 85, достижения 3
        response = self.client.get(reverse("podbor") + "?all=1")
        self.assertEqual(response.context["best_sum"], 255)
        html = response.content.decode()
        self.assertIn('для суммы <button type="button" aria-expanded="false" aria-controls="panel-sum" data-sentence-toggle>'
                      '<span data-live="s-sum"><span class="num">255</span></span></button>', html)
        # Панель «Баллы ЕГЭ» — встроенный блок: заполненные предметы и достижения строкой, без кнопок «Изменить»
        from apps.recs.tests import markup
        self.assertEqual(markup.exams_inline(html)["main"],
                         [("Русский язык", "90"), ("Математика (профильная)", "80"), ("Информатика", "85"), ("Достижения", "3")])
        self.assertNotIn('class="podbor-exams', html)
        self.assertNotIn(">Изменить</a>", html)
        self.assertNotIn("Как посчитали", html)
        self.assertNotIn("program-card__sum", html)

    def test_exams_form_wrong_score_has_only_field_error(self):
        response = self.client.post(reverse("exams"), {"subject_math": 120, "bonus": 0})
        form = response.context["form"]
        self.assertIn("subject_math", form.errors)
        self.assertFalse(form.non_field_errors())

    def test_exams_form_requires_something(self):
        response = self.client.post(reverse("exams"), {"bonus": 0})
        self.assertEqual(response.status_code, 200)
        self.assertTrue(response.context["form"].errors)

    def test_pages_open(self):
        self.post_exams()
        for url in [reverse("podbor"), reverse("podbor") + "?areas=it&place=budget&city=Москва&max_fee=500000",
                    reverse("exams"), reverse("home"), reverse("feed"),
                    reverse("university_detail", args=["tu"])]:
            with self.subTest(url=url):
                self.assertEqual(self.client.get(url).status_code, 200)

    def test_saved_list_and_profile(self):
        user = User.objects.create_user(email="b@b.ru", password="pass12345!")
        self.client.force_login(user)
        self.post_exams()
        self.client.post(reverse("toggle_saved", args=[self.prog.pk]))
        self.assertTrue(SavedProgram.objects.filter(user=user, program=self.prog).exists())

        response = self.client.get(reverse("profile"))
        self.assertEqual(response.status_code, 200)
        self.assertEqual(len(response.context["saved"]), 1)
        self.assertEqual(response.context["best_sum"], 255)  # сумма трёх лучших, как во фразе подбора
        self.assertEqual(response.context["bonus"], 3)
        self.assertContains(response, 'Лучшая сумма трёх — <span class="num">255</span>.')
        self.assertIn(("Достижения", "3"), markup_exams(response.content.decode())["main"])

        self.client.post(reverse("toggle_saved", args=[self.prog.pk]))
        self.assertFalse(SavedProgram.objects.exists())


class ExportScoresTests(PodborTestCase):
    def test_roundtrip_with_natural_keys(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "scores.json"
            call_command("export_scores", output=str(path), stdout=io.StringIO())
            data = json.loads(path.read_text(encoding="utf-8"))
            self.assertTrue(all("pk" not in row for row in data))

            # «Другой компьютер»: вузов, программ и баллов нет, направления и предметы есть
            University.objects.all().delete()
            self.assertEqual(PassingScore.objects.count(), 0)
            call_command("loaddata", str(path), verbosity=0)
            self.assertEqual(PassingScore.objects.count(), 5)
            self.assertEqual(Program.objects.get(name="Разработка ПО").subjects.count(), 4)

            # Повторная загрузка не создаёт дублей
            call_command("loaddata", str(path), verbosity=0)
            self.assertEqual(PassingScore.objects.count(), 5)
            self.assertEqual(Program.objects.count(), 2)
