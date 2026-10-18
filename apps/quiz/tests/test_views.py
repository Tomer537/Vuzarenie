import re

from django.test import TestCase
from django.urls import reverse

from apps.accounts.models import User

from .. import services
from ..models import QuizItem, QuizResult
from ..testing import make_quiz_result

OLD_SCORES = {"realistic": 10, "investigative": 90}


class QuizClientMixin:
    fixtures = ["quiz", "quiz_items"]

    def run_data(self):
        return self.client.session[services.RUN_KEY]

    def answer(self, choice="a", step=None, **headers):
        step = len(self.run_data()["answers"]) if step is None else step
        return self.client.post(reverse("quiz_answer"), {"choice": choice, "step": step}, **headers)

    def finish_quiz(self, choice="a"):
        """Проходит тест до конца без JS. Возвращает последний ответ сервера."""
        self.client.get(reverse("quiz") + "?again=1")
        for _ in range(40):
            response = self.answer(choice)
            if response["Location"] == reverse("quiz_result"):
                return response
        self.fail("Тест не закончился за 40 ответов")


class QuizRedirectTests(QuizClientMixin, TestCase):
    """Пройденный тест: /test/ ведёт на результат, новое прохождение — только по ?again=1."""

    def login_with_result(self):
        user = User.objects.create_user(email="a@a.ru", password="pass12345!")
        make_quiz_result(user, ["investigative"], ["physics", "chemistry"])
        self.client.force_login(user)
        return user

    def test_guest_without_result_sees_question(self):
        response = self.client.get(reverse("quiz"))
        self.assertEqual(response.status_code, 200)
        self.assertTemplateUsed(response, "quiz/quiz.html")
        self.assertContains(response, 'name="choice" value="none"')

    def test_guest_with_result_in_session_goes_to_result(self):
        self.finish_quiz()
        response = self.client.get(reverse("quiz"))
        self.assertRedirects(response, reverse("quiz_result"), fetch_redirect_response=False)

    def test_user_with_result_goes_to_result(self):
        self.login_with_result()
        response = self.client.get(reverse("quiz"))
        self.assertRedirects(response, reverse("quiz_result"), fetch_redirect_response=False)

    def test_user_with_result_can_retake(self):
        self.login_with_result()
        response = self.client.get(reverse("quiz") + "?again=1")
        self.assertEqual(response.status_code, 200)
        self.assertTemplateUsed(response, "quiz/quiz.html")

    def test_retake_saves_new_result(self):
        user = self.login_with_result()
        self.finish_quiz()
        self.assertEqual(user.quiz_results.count(), 2)  # старый результат остаётся в истории
        self.assertEqual(user.quiz_results.first().version, 2)
        self.assertTrue(user.quiz_results.first().answers)

    def test_old_result_counts_as_no_result(self):
        user = User.objects.create_user(email="old@a.ru", password="pass12345!")
        QuizResult.objects.create(user=user, version=1, scores=OLD_SCORES)
        self.client.force_login(user)
        self.assertEqual(self.client.get(reverse("quiz")).status_code, 200)
        self.assertContains(self.client.get(reverse("quiz_result")), "Тест обновился")

    def test_unfinished_run_continues_even_with_result(self):
        """?again=1 нужен только чтобы начать: дальше /test/ показывает незаконченное прохождение."""
        self.login_with_result()
        self.client.get(reverse("quiz") + "?again=1")
        self.answer()
        self.assertEqual(self.client.get(reverse("quiz")).status_code, 200)


class QuizFlowTests(QuizClientMixin, TestCase):
    """План адаптивного теста, 12.1, № 11–16."""

    def test_11_reload_shows_same_pair(self):
        first = self.client.get(reverse("quiz")).context["question"]
        again = self.client.get(reverse("quiz")).context["question"]
        self.assertEqual((first["pair"].a, first["pair"].b), (again["pair"].a, again["pair"].b))
        self.assertEqual(again["number"], 1)

    def test_12_old_step_does_not_add_answer(self):
        self.client.get(reverse("quiz"))
        self.answer(step=0)
        self.answer(step=0)  # двойной клик: второй запрос с тем же step
        self.assertEqual(len(self.run_data()["answers"]), 1)

    def test_12_unknown_choice_is_ignored(self):
        self.client.get(reverse("quiz"))
        self.answer(choice="left")
        self.assertEqual(self.run_data()["answers"], [])

    def test_13_without_js_redirects_303(self):
        self.client.get(reverse("quiz"))
        response = self.answer()
        self.assertEqual(response.status_code, 303)
        self.assertEqual(response["Location"], reverse("quiz"))
        last = self.finish_quiz()
        self.assertEqual(last.status_code, 303)
        self.assertEqual(last["Location"], reverse("quiz_result"))
        self.assertNotIn(services.RUN_KEY, self.client.session)

    def test_answer_records_choice_kind_and_time(self):
        self.client.get(reverse("quiz"))
        self.answer("b")
        recorded = self.run_data()["answers"][0]
        self.assertEqual((recorded["choice"], recorded["kind"]), ("b", "pair"))
        self.assertIsInstance(recorded["ms"], int)

    def test_14_json_gives_html_then_redirect(self):
        self.client.get(reverse("quiz"))
        response = self.answer(HTTP_ACCEPT="application/json")
        self.assertEqual(response.status_code, 200)
        self.assertIn("Вопрос 2", response.json()["html"])
        self.assertNotIn("<html", response.json()["html"])
        for _ in range(40):
            data = self.answer(HTTP_ACCEPT="application/json").json()
            if "redirect" in data:
                break
        top_types = self.client.session[services.RESULT_KEY]["top_types"]
        self.assertEqual(data, {"redirect": reverse("quiz_result"), "lead_type": top_types[0] if top_types else ""})

    def finish_quiz_json(self, prefer_type):
        """Проходит тест через JSON, выбирая занятие типа prefer_type, когда оно есть в паре.

        Перед каждым ответом shown_at сдвигается на 3 с назад: иначе ответы в тесте приходят
        за миллисекунды и результат всегда unclear (too_fast). Возвращает последний JSON."""
        self.client.get(reverse("quiz"))
        for _ in range(40):
            session = self.client.session
            run = session[services.RUN_KEY]
            run["shown_at"] -= 3
            session.save()
            pair = services.engine.replay(services.load_bank(), run["seed"], run["answers"]).pending
            choice = "b" if QuizItem.objects.get(pk=pair.b).type_code == prefer_type else "a"
            data = self.answer(choice, HTTP_ACCEPT="application/json").json()
            if "redirect" in data:
                return data
        self.fail("Тест не закончился за 40 ответов")

    def test_final_json_gives_lead_type(self):
        data = self.finish_quiz_json("artistic")
        top_types = self.client.session[services.RESULT_KEY]["top_types"]
        self.assertEqual(top_types[0], "artistic")
        self.assertEqual(data, {"redirect": reverse("quiz_result"), "lead_type": "artistic"})

    def test_final_json_lead_type_empty_when_unclear(self):
        self.client.get(reverse("quiz"))
        for _ in range(40):
            data = self.answer("none", HTTP_ACCEPT="application/json").json()
            if "redirect" in data:
                break
        self.assertEqual(self.client.session[services.RESULT_KEY]["confidence"], "unclear")
        self.assertEqual(data["lead_type"], "")

    def test_15_guest_result_moves_to_profile_on_login(self):
        self.finish_quiz()
        guest = self.client.session[services.RESULT_KEY]
        user = User.objects.create_user(email="g@a.ru", password="pass12345!")
        self.client.login(email="g@a.ru", password="pass12345!")
        saved = user.quiz_results.get()
        for field in services.RESULT_FIELDS:
            self.assertEqual(getattr(saved, field), guest[field], field)
        self.assertNotIn(services.RESULT_KEY, self.client.session)

    def test_15_unfinished_run_survives_login(self):
        self.client.get(reverse("quiz"))
        self.answer()
        seed = self.run_data()["seed"]
        User.objects.create_user(email="g@a.ru", password="pass12345!")
        self.client.login(email="g@a.ru", password="pass12345!")
        self.assertEqual(self.run_data()["seed"], seed)
        self.assertEqual(self.client.get(reverse("quiz")).context["question"]["number"], 2)

    def test_16_restart_gives_new_seed(self):
        self.client.get(reverse("quiz"))
        self.answer()
        seed = self.run_data()["seed"]
        response = self.client.post(reverse("quiz_restart"))
        self.assertEqual(response.status_code, 303)
        self.assertNotEqual(self.run_data()["seed"], seed)
        self.assertEqual(self.run_data()["answers"], [])

    def test_progress_never_goes_back(self):
        self.client.get(reverse("quiz"))
        seen = []
        for _ in range(15):
            self.answer()
            seen.append(self.client.get(reverse("quiz")).context["question"]["progress"])
        self.assertEqual(seen, sorted(seen))


class ResultPageTests(TestCase):
    """Заголовок и подпись результата по confidence (план адаптивного теста, 6.3)."""

    fixtures = ["quiz"]

    def setUp(self):
        self.user = User.objects.create_user(email="r@a.ru", password="pass12345!")
        self.client.force_login(self.user)

    def page(self, top_types, confidence, reason="", **fields):
        areas = {"artistic": ["design", "media"], "social": ["psychology"], "realistic": ["it"]}
        top_areas = [a for t in top_types for a in areas[t]][:4]
        make_quiz_result(self.user, top_types, top_areas, confidence, reason=reason, **fields)
        return self.client.get(reverse("quiz_result"))

    def headline(self, response):
        """Имена в огромном заголовке: [(тип, имя)]."""
        html = response.content.decode()
        h1 = html[html.index('<h1 class="giant'):html.index("</h1>")]
        return re.findall(r'<span class="fill c--(\w+)">([^<]+)</span>', h1)

    def test_clear(self):
        response = self.page(["artistic"], "clear")
        self.assertEqual(self.headline(response), [("artistic", "Творец")])
        self.assertContains(response, "Вам интересно придумывать и создавать своё. "
                                      '<span class="g">Этот луч вашей вспышки горит сильнее всего.</span>')
        self.assertNotContains(response, "Результат неоднозначный")

    def test_mixed_with_three_types_names_all_three(self):
        response = self.page(["artistic", "social", "realistic"], "mixed")
        self.assertEqual(self.headline(response), [("artistic", "Творец"), ("social", "Социальный"), ("realistic", "Практик")])
        self.assertContains(response, '<span class="result__and">,</span><br>')  # «Творец,» — перенос после первого
        self.assertContains(response, "Вам интересно придумывать и создавать своё, помогать людям и делать руками "
                                      "и видеть результат.")
        self.assertContains(response, "Эти три луча вашей вспышки горят сильнее всего.")
        self.assertContains(response, "Результат неоднозначный")

    def test_mixed_with_one_or_two_types_names_them_softly(self):
        response = self.page(["artistic"], "mixed")
        self.assertEqual(self.headline(response), [("artistic", "Творец")])
        self.assertContains(response, "Результат неоднозначный: это подсказка, с чего начать поиск.")
        response = self.page(["artistic", "social"], "mixed")
        self.assertEqual(self.headline(response), [("artistic", "Творец"), ("social", "Социальный")])
        self.assertContains(response, '<br> <span class="result__and">и</span> ')
        self.assertContains(response, "Эти два луча вашей вспышки горят сильнее всего.")
        self.assertContains(response, "Результат неоднозначный: это подсказка, с чего начать поиск.")

    def test_phrase_closes_clause_before_and(self):
        from apps.catalog.labels import join_ru

        self.assertEqual(join_ru(["разбираться, как всё устроено", "помогать людям"]),
                         "разбираться, как всё устроено, и помогать людям")
        self.assertEqual(join_ru(["помогать людям", "разбираться, как всё устроено"]),
                         "помогать людям и разбираться, как всё устроено")
        self.assertEqual(join_ru(["а", "б", "в"]), "а, б и в")
        self.assertEqual(join_ru(["а"]), "а")

    def test_areas_flash_and_links(self):
        from apps.catalog.models import Direction, Program, University

        uni = University.objects.create(name="У", slug="u", city="Москва")
        design = Direction.objects.create(code="54.03.01", name="Дизайн")
        for n in range(3):
            Program.objects.create(university=uni, direction=design, name=f"Дизайн {n}")
        response = self.page(["artistic", "social"], "clear")
        areas = {a.code: a for a in response.context["areas"]}
        self.assertEqual(areas["design"].programs_count, 3)  # сумма программ направлений области
        self.assertEqual(areas["psychology"].programs_count, 0)
        self.assertContains(response, '<span class="fill is-on c--artistic">Дизайн и искусство</span>'
                                      '<span class="alist__n num">3 программы</span>')
        self.assertContains(response, 'href="/podbor/?areas=design&amp;only_areas=on"')
        self.assertEqual(response.context["podbor_url"],
                         "/podbor/?areas=design&areas=media&areas=psychology&only_areas=on")
        # Вспышка: горят сильные, по очереди при появлении, сильнейший первым
        self.assertContains(response, 'data-lit="artistic social" data-play="view" data-order="artistic social" '
                                      'data-start="300" data-step="350" role="img"')
        self.assertEqual(response.context["giant_chars"], len("Социальный"))
        self.assertContains(response, 'style="--chars: 10"')
        response = self.page(["artistic", "social", "realistic"], "clear")
        self.assertEqual(response.context["giant_chars"], len("Социальный"))  # «Творец,» с запятой короче
        response = self.page(["social", "artistic", "realistic"], "clear")
        self.assertEqual(response.context["giant_chars"], len("Социальный,"))  # запятая на строке первого имени
        self.assertContains(response, "js/result.js")

    def test_unclear_texts_by_reason(self):
        response = self.page([], "unclear", reason="too_fast")
        self.assertContains(response, "Не удалось определить тип интересов</h1>")
        self.assertContains(response, "Ответы были слишком быстрыми")
        self.assertNotContains(response, "Ответы не дали однозначного результата")
        self.assertNotContains(response, "Предварительный результат:")  # все типы 50% — сильных нет
        response = self.page([], "unclear", reason="inconsistent")
        self.assertContains(response, "Ответы не дали однозначного результата")
        self.assertNotContains(response, "Ответы были слишком быстрыми")
        response = self.page([], "unclear", reason="undecided")
        self.assertContains(response, "Выберите интересующие области в подборе")
        self.assertEqual(response.context["areas"], [])

    # Случай #55: Практик 78, Предприниматель 74, Организатор 56 — по 5.3 два сильных типа
    SCORES_55 = {"realistic": 78, "enterprising": 74, "conventional": 56, "investigative": 36,
                 "social": 35, "artistic": 21}

    def test_too_fast_names_likely_types_without_marking(self):
        response = self.page([], "unclear", reason="too_fast", scores=self.SCORES_55)
        self.assertContains(response, "Предварительный результат: Практик, Предприниматель</p>")
        self.assertEqual(response.context["top"], [])
        self.assertEqual(response.context["areas"], [])
        self.assertNotContains(response, "result-desc")      # без описаний типов
        html = response.content.decode()
        self.assertEqual(len(re.findall(r'<li><span class="fill c--\w+">', html)), 6)  # все шесть типов строками
        self.assertNotIn("is-on", html)  # сильных типов нет — заливать нечего

    def test_likely_only_for_too_fast(self):
        response = self.page([], "unclear", reason="inconsistent", scores=self.SCORES_55)
        self.assertNotContains(response, "Предварительный результат:")
        self.assertEqual(response.context["likely"], [])

    def test_too_fast_with_four_strong_types_names_none(self):
        scores = {"realistic": 70, "enterprising": 68, "conventional": 66, "investigative": 64,
                  "social": 30, "artistic": 20}
        response = self.page([], "unclear", reason="too_fast", scores=scores)
        self.assertNotContains(response, "Предварительный результат:")


class UnclearInterestsTextTests(TestCase):
    """При unclear текст про подбор — по тому, что там на самом деле отмечено (5)."""

    fixtures = ["quiz"]

    def setUp(self):
        self.user = User.objects.create_user(email="r@a.ru", password="pass12345!")
        self.client.force_login(self.user)
        make_quiz_result(self.user, [], [], "unclear")

    def test_no_interests_shows_all(self):
        response = self.client.get(reverse("quiz_result"))
        self.assertContains(response, "По тесту подходящие области не определены. В подборе доступны все области.")

    def test_manual_interests_named(self):
        from apps.recs.store import UserStore

        store = UserStore(self.user)
        store.set("it", "on", "manual")
        store.set("math", "on", "manual")
        store.set("design", "off", "manual")  # «не моё» — не называем
        response = self.client.get(reverse("quiz_result"))
        self.assertContains(response, "По тесту подходящие области не определены. В подборе сохранён ваш выбор: "
                                      "Программирование и IT, Математика и анализ данных.")
        self.assertNotContains(response, "показываем все")

    def test_all_areas_mode_shows_all(self):
        from apps.recs.store import UserStore

        UserStore(self.user).set_all_areas(True)
        response = self.client.get(reverse("quiz_result"))
        self.assertContains(response, "В подборе доступны все области.")

    def test_guest_after_unclear_quiz_keeps_manual(self):
        from apps.quiz.testing import finish_quiz

        from apps.recs.store import SessionStore

        self.client.logout()
        session = self.client.session
        SessionStore(session).set("design", "on", "manual")  # гость отметил дизайн сам
        session.save()
        finish_quiz(self.client, [], [], "unclear")  # потом прошёл тест без явного типа
        response = self.client.get(reverse("quiz_result"))
        self.assertContains(response, "В подборе сохранён ваш выбор: Дизайн и искусство.")


class QuizPaperMarkupTests(QuizClientMixin, TestCase):
    """Тест на бумаге (docs/redesign-v5/PROMPT.md, 6.3 и 8): мини-вспышка с долями ответов за тип,
    занятия — строки .fill цвета своего типа, счётчик над сценой."""

    def question(self):
        return self.client.get(reverse("quiz")).context["question"]

    def test_first_question_markup(self):
        response = self.client.get(reverse("quiz"))
        question = response.context["question"]
        items = QuizItem.objects.select_related("interest_type", "area__main_type").in_bulk([question["pair"].a, question["pair"].b])
        self.assertEqual(question["item_a_type"], items[question["pair"].a].type_code)
        self.assertEqual(question["item_b_type"], items[question["pair"].b].type_code)
        self.assertContains(response, f'class="opt fill c--{question["item_a_type"]}">')
        self.assertContains(response, f'class="opt fill c--{question["item_b_type"]}">')
        self.assertContains(response, '<p class="opts__or" aria-hidden="true">или</p>')
        self.assertContains(response, 'class="flash qtop__flash" data-flash')
        self.assertContains(response, ">Около 5 минут</p>")  # первый вопрос
        self.assertContains(response, "data-quiz-restart hidden")  # «Начать заново» — со второго вопроса
        self.assertEqual(set(services.json.loads(question["levels"]).values()), {0})  # ответов ещё нет

    def test_levels_count_answers_per_type(self):
        self.question()
        chosen = []
        for _ in range(4):
            question = self.question()
            chosen.append(question["item_a_type"])
            self.answer("a")
        self.answer("none")  # «Не могу выбрать» за тип не считается
        levels = services.json.loads(self.question()["levels"])
        for type_code in set(chosen):
            self.assertAlmostEqual(levels[type_code], round(min(1, chosen.count(type_code) / 6), 3))
        self.assertEqual(sum(1 for v in levels.values() if v), len(set(chosen)))

    def test_counter_after_first_answer(self):
        self.question()
        self.answer("a")
        response = self.client.get(reverse("quiz"))
        question = response.context["question"]
        self.assertContains(response, f'<b>Вопрос {question["number"]}</b> · осталось около {question["remaining"]}')
        self.assertNotContains(response, "data-quiz-restart hidden")

    def test_flash_changes_only_ray_brightness(self):
        """Принцип вспышки (PROMPT 4.1): лучи строятся один раз, потом меняется только прозрачность цветного слоя —
        ни длины, ни размера, ни трансформаций по ходу теста."""
        import pathlib
        js = pathlib.Path("static/js/flash.js").read_text()
        self.assertEqual(set(re.findall(r"\.style\.(\w+)\s*=", js)), {"opacity", "stopColor"})
        dynamic = js[js.index("function tween("):js.index("function build(")]
        dynamic += js[js.index("return function set("):js.index("function levels(")]
        self.assertNotIn("setAttribute", dynamic)
        self.assertNotIn("transform", dynamic)
        self.assertEqual(re.findall(r"\.style\.(\w+)\s*=", dynamic), ["opacity", "opacity"])

    def test_json_block_carries_levels_and_count(self):
        self.question()
        response = self.answer("a", HTTP_ACCEPT="application/json")
        html = response.json()["html"]
        self.assertRegex(html, r'data-levels="\{&quot;realistic&quot;: [0-9.]+')
        self.assertIn("<template data-quiz-count><b>Вопрос 2</b>", html)
